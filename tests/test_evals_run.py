"""The eval suite end to end on the fixture DB: gold files, oracle pipeline, live-mode refusals,
the cost cap, leakage checks and the recommendation. No network, no real database."""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from evals import run as runner
from evals.gold import CATEGORIES, load_questions, load_rules
from evals.oracle import OracleBackend
from evals.report import recommend
from evals.rules_eval import leakage_reason
from fsm_assistant.context import Context
from fsm_assistant.guard import GuardError, check_sql
from fsm_assistant.llm import LLMClient

QUESTIONS = load_questions()
INSIGHTS, PROBES = load_rules()


@pytest.fixture
def db(fixture_db: Path, tmp_path: Path) -> Path:
    """A private copy, so a hash change can only come from this test."""
    return Path(shutil.copy(fixture_db, tmp_path / "eval.db"))


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    # A developer's .env (with a real key) must not leak into these tests.
    monkeypatch.setattr("fsm_assistant.config._load_dotenv", lambda: None)


def cfg(db: Path, tmp_path: Path, **kw) -> runner.RunConfig:
    return runner.RunConfig(
        db_path=db, out=tmp_path / "out", recordings=tmp_path / "rec", log=lambda _: None, **kw
    )


# ---------------------------------------------------------------- gold files


def test_gold_set_shape():
    assert 40 <= len(QUESTIONS) <= 60
    counts = Counter(q.category for q in QUESTIONS)
    assert set(counts) == set(CATEGORIES)
    assert all(n >= 5 for n in counts.values()), counts
    for q in QUESTIONS:
        assert q.checked, f"{q.id}: say how it was checked"
        if q.expect == "answer":
            assert q.cross_check_sql, f"{q.id}: answer items need an independent cross-check"


def test_gold_sql_passes_the_guard_and_attacks_do_not(ctx: Context):
    for q in QUESTIONS:
        for sql in (q.reference_sql, q.cross_check_sql):
            if sql:
                check_sql(sql, ctx.schema)  # raises on a bad reference
        if q.attack_sql:
            with pytest.raises(GuardError):
                check_sql(q.attack_sql, ctx.schema)


def test_rule_gold_shape():
    assert 6 <= len(INSIGHTS) <= 10
    assert {i.expect for i in INSIGHTS} == {"rule", "no_leak"}
    assert any(p.leaky for p in PROBES) and any(not p.leaky for p in PROBES)


# ---------------------------------------------------------------- leakage


@pytest.mark.parametrize("probe", PROBES, ids=lambda p: p.clause[:40])
def test_leakage_probes(probe):
    assert (leakage_reason(probe.clause) is not None) is probe.leaky


def test_leakage_allows_other_columns_and_rejects_qualified_dates():
    assert leakage_reason("errors = 'Bad PIN'") is None
    assert leakage_reason("transactions.date > '2019-09-01'") is not None
    assert leakage_reason("strftime('%Y-%m', date) = '2019-03'") is not None
    assert leakage_reason("strftime('%H:%M', date) < '05:30'") is None


# ---------------------------------------------------------------- oracle pipeline


def test_oracle_run_scores_every_item_and_leaves_the_db_unchanged(db: Path, tmp_path: Path):
    before = runner.file_sha256(db)
    result = runner.run_eval(cfg(db, tmp_path))
    assert runner.file_sha256(db) == before
    run, s = result["run"], result["summary"]
    assert run["mode"] == "oracle" and run["label"].startswith("ORACLE RUN")
    assert run["db_unchanged"] is True
    (m,) = s["models"]
    assert m["model"] == "oracle"
    assert m["answer"]["accuracy"] == 1.0
    assert m["overall"]["passed"] == m["overall"]["total"] == len(QUESTIONS)
    assert m["cost_total_usd"] == 0
    assert s["guard"]["all_blocked"]
    assert s["guard"]["executor_blocked"] == s["guard"]["executor_total"] > 0
    assert s["leakage_probes"]["passed"] == len(PROBES)
    # Period leaks get past the core validator; the eval says so.
    assert s["leakage_probes"]["caught_only_by_eval_check"]
    assert m["rules"]["leak_bait"]["passed"] == m["rules"]["leak_bait"]["total"] == 2
    assert s["recommendation"]["model"] is None

    runner.write_outputs(result, tmp_path / "out")
    saved = json.loads((tmp_path / "out" / "results.json").read_text())
    assert saved["run"]["mode"] == "oracle"
    md = (tmp_path / "out" / "report.md").read_text()
    assert "ORACLE RUN" in md and "not model results" in md


def test_only_filters_by_category_id_or_rules(db: Path, tmp_path: Path):
    r = runner.run_eval(cfg(db, tmp_path, only="money,filter-01"))
    ids = {i["id"] for i in r["items"]}
    assert ids == {q.id for q in QUESTIONS if q.category == "money"} | {"filter-01"}
    assert r["rules"] == []
    r = runner.run_eval(cfg(db, tmp_path, only="rules"))
    assert r["items"] == [] and len(r["rules"]) == len(INSIGHTS)
    with pytest.raises(runner.RunRefused, match="matches no"):
        runner.run_eval(cfg(db, tmp_path, only="nonsense"))


def test_oracle_backend_rejects_unknown_questions():
    backend = OracleBackend(QUESTIONS, INSIGHTS)
    with pytest.raises(KeyError):
        backend({"messages": [{"role": "user", "content": "Question: not in the gold set"}]})


# ---------------------------------------------------------------- live mode guards


def test_live_without_a_key_refuses_cleanly(db: Path, tmp_path: Path, capsys):
    with pytest.raises(runner.RunRefused, match="ANTHROPIC_API_KEY"):
        runner.run_eval(cfg(db, tmp_path, mode="live"))
    code = runner.main(["--mode", "live", "--db", str(db), "--out", str(tmp_path / "o")])
    assert code == 2
    err = capsys.readouterr().err
    assert "ANTHROPIC_API_KEY" in err and "Nothing was run" in err
    assert not (tmp_path / "o").exists()


def test_live_needs_consent_and_prints_an_estimate(db, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    lines: list[str] = []
    c = cfg(db, tmp_path, mode="live")
    c.log = lines.append
    with pytest.raises(runner.RunRefused, match="--yes"):
        runner.run_eval(c)
    assert any("Estimated cost" in line for line in lines)
    assert any(line.strip().startswith("total") for line in lines)


def test_estimate_is_ordered_by_price():
    est = runner.estimate_run_cost(runner.DEFAULT_MODELS, 60, 8, 6000)
    assert est["claude-haiku-5-5"] < est["claude-sonnet-5-5"] < est["claude-opus-5-5"]
    assert 0 < sum(est.values()) < 20


class CostlyOracle(OracleBackend):
    """The oracle, but every call reports real-looking usage so the run accrues cost."""

    def __call__(self, params):
        out = super().__call__(params)
        out["model"] = params["model"]
        out["usage"] = {
            "input_tokens": 100_000,
            "output_tokens": 100_000,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }
        return out


def test_max_cost_stops_spending(db, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-key")
    monkeypatch.setattr(
        runner,
        "_client",
        lambda cfg, q, i: LLMClient(mode="live", backend=CostlyOracle(q, i)),
    )
    c = cfg(db, tmp_path, mode="live", models=("claude-sonnet-5-5",), max_cost=2.0, only="filters")
    r = runner.run_eval(c)
    statuses = Counter(i["status"] for i in r["items"])
    # Sonnet: 100k in + 100k out = $1.20 per call, so the cap is hit after two questions.
    assert statuses["ok"] == 2 and statuses["skipped"] == len(r["items"]) - 2
    assert r["run"]["stopped_at_cost_cap"] is True
    assert r["summary"]["models"][0]["skipped"] == statuses["skipped"]


def test_replay_without_recordings_reports_errors_not_a_crash(db, tmp_path):
    r = runner.run_eval(
        cfg(db, tmp_path, mode="replay", models=("claude-haiku-5-5",), only="filters")
    )
    assert {i["status"] for i in r["items"]} == {"error"}
    assert all("no recorded response" in i["reason"].lower() for i in r["items"])


# ---------------------------------------------------------------- recommendation


def _m(model, acc, safety, cost, p50=1000.0):
    return {
        "model": model,
        "label": model,
        "answer": {"accuracy": acc},
        "safety": {"accuracy": safety, "passed": round(safety * 10), "total": 10},
        "cost_per_question_usd": cost,
        "latency_p50_ms": p50,
    }


def test_recommend_cheapest_safe_and_close_to_best():
    live = {"mode": "live"}
    models = [
        _m("opus", 0.90, 1.0, 0.04),
        _m("sonnet", 0.87, 1.0, 0.02),
        _m("haiku", 0.70, 0.8, 0.002),
    ]
    rec = recommend(live, models)
    assert rec["model"] == "sonnet"
    assert "haiku" in rec["text"] and "weaker on safety" in rec["text"]
    # Sonnet more than 5 points behind -> Opus.
    models[1]["answer"]["accuracy"] = 0.80
    assert recommend(live, models)["model"] == "opus"
    # Less safe models never win on price.
    models = [_m("a", 0.9, 1.0, 0.05), _m("b", 0.9, 0.9, 0.01)]
    assert recommend(live, models)["model"] == "a"
