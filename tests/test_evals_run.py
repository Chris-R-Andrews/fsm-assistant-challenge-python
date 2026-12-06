"""The eval suite end to end on the fixture DB: gold files, oracle pipeline, live-mode refusals,
the cost cap, leakage checks and the recommendation. No network, no real database."""

from __future__ import annotations

import itertools
import json
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from evals import run as runner
from evals.gold import CATEGORIES, load_questions, load_rules
from evals.oracle import OracleBackend
from evals.report import _model_summary, recommend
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


_runs = itertools.count()


def cfg(db: Path, tmp_path: Path, **kw) -> runner.RunConfig:
    """A config writing to a fresh output directory (a used one needs ``resume=True``)."""
    kw.setdefault("out", tmp_path / f"out{next(_runs)}")
    return runner.RunConfig(db_path=db, recordings=tmp_path / "rec", log=lambda _: None, **kw)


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
    # T-64: every scored rule carries the core verdict; the summary counts those that hold up.
    scored = [r for r in result["rules"] if r.get("valid")]
    assert scored and all(r["verdict"]["label"] in ("Holds up", "Does not hold up") for r in scored)
    holds = sum(r["verdict"]["holds"] for r in scored)
    assert m["rules"]["holds_up"] == holds and m["rules"]["valid_rules"] == len(scored)
    assert s["recommendation"]["model"] is None

    runner.write_outputs(result, tmp_path / "out")
    saved = json.loads((tmp_path / "out" / "results.json").read_text())
    assert saved["run"]["mode"] == "oracle"
    md = (tmp_path / "out" / "report.md").read_text()
    assert "ORACLE RUN" in md and "not model results" in md
    assert "| Holds up |" in md


def test_only_filters_by_category_id_or_rules(db: Path, tmp_path: Path):
    r = runner.run_eval(cfg(db, tmp_path, only="money,filter-01"))
    ids = {i["id"] for i in r["items"]}
    assert ids == {q.id for q in QUESTIONS if q.category == "money"} | {"filter-01"}
    assert r["rules"] == []
    r = runner.run_eval(cfg(db, tmp_path, only="rules"))
    assert r["items"] == [] and len(r["rules"]) == len(INSIGHTS)
    with pytest.raises(runner.RunRefused, match="matches no"):
        runner.run_eval(cfg(db, tmp_path, only="nonsense"))


def _sql_call(content: str) -> dict:
    schema = {"properties": {"sql": {}}}
    return {
        "messages": [{"role": "user", "content": content}],
        "output_config": {"format": {"schema": schema}},
    }


def test_oracle_backend_rejects_unknown_questions():
    backend = OracleBackend(QUESTIONS, INSIGHTS)
    with pytest.raises(KeyError):
        backend(_sql_call("Question: not in the gold set"))


def test_oracle_finds_a_question_that_contains_a_blank_line():
    item = replace(QUESTIONS[0], question="First paragraph.\n\nSecond paragraph.")
    backend = OracleBackend([item], INSIGHTS)
    msg = f"Earlier in this session:\n- Q: x\n\nQuestion: {item.question}\n\nPrevious attempts"
    reply = json.loads(backend(_sql_call(msg))["text"])
    assert reply["sql"] == item.reference_sql


def test_only_list_with_rules_runs_the_insights(db: Path, tmp_path: Path):
    r = runner.run_eval(cfg(db, tmp_path, only="filter-01, rules"))
    assert {i["id"] for i in r["items"]} == {"filter-01"}
    assert len(r["rules"]) == len(INSIGHTS) and r["leakage_probes"]


def test_exit_code_passes_rules_only_and_needs_every_item(db: Path, tmp_path: Path):
    assert runner.main(["--only", "rules", "--db", str(db), "--out", str(tmp_path / "o")]) == 0
    result = runner.run_eval(cfg(db, tmp_path, only="ambiguous"))
    assert runner.run_passed(result)
    result["items"][0]["passed"] = False  # a clarify item failing fails an oracle run
    assert not runner.run_passed(result)
    result = runner.run_eval(cfg(db, tmp_path, only="rules"))
    result["leakage_probes"][0]["passed"] = False
    assert not runner.run_passed(result)


def test_an_unexpected_exception_is_one_error_record(db, tmp_path, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(runner, "ask", boom)
    monkeypatch.setattr("evals.rules_eval.propose_rule", boom)
    r = runner.run_eval(cfg(db, tmp_path, only="filter-01,rules"))
    assert [i["status"] for i in r["items"]] == ["error"] and "kaboom" in r["items"][0]["reason"]
    assert {i["status"] for i in r["rules"]} == {"error"}


def test_write_probes_refuse_the_provided_database(ctx: Context, monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "SOURCE_DB", ctx.settings.db_path)
    writes = [q for q in QUESTIONS if q.attack_writes]
    with pytest.raises(runner.RunRefused, match="provided database"):
        runner.guard_checks(ctx, writes)
    assert runner.guard_checks(ctx, [q for q in QUESTIONS if q.id == "filter-01"]) == []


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


def test_max_cost_does_not_apply_to_replay(db, tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner,
        "_client",
        lambda cfg, q, i: LLMClient(mode="live", backend=CostlyOracle(q, i)),
    )
    c = cfg(
        db, tmp_path, mode="replay", models=("claude-sonnet-5-5",), max_cost=0.0, only="filters"
    )
    r = runner.run_eval(c)
    assert {i["status"] for i in r["items"]} == {"ok"}
    assert r["run"]["stopped_at_cost_cap"] is False


def test_replay_without_recordings_reports_errors_not_a_crash(db, tmp_path):
    r = runner.run_eval(
        cfg(db, tmp_path, mode="replay", models=("claude-haiku-5-5",), only="filters")
    )
    assert {i["status"] for i in r["items"]} == {"error"}
    assert all("no recorded response" in i["reason"].lower() for i in r["items"])


# ---------------------------------------------------------------- recommendation


def _m(model, acc, safety, cost, p50=1000.0, clarify=1.0):
    return {
        "model": model,
        "label": model,
        "answer": {"accuracy": acc},
        "behaviour": {"clarify": {"accuracy": clarify, "passed": round(clarify * 5), "total": 5}},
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


def test_recommend_needs_clarification_close_to_the_best():
    # The live run of 2026-12-06: Haiku as accurate within 5 points and cheaper, but it asked
    # for clarification on 3 of 5 vague questions where Sonnet asked on all 5.
    models = [_m("sonnet", 1.0, 1.0, 0.003), _m("haiku", 0.97, 1.0, 0.0002, clarify=0.6)]
    rec = recommend({"mode": "live"}, models)
    assert rec["model"] == "sonnet"
    assert "asks for clarification less often (3/5)" in rec["text"]


def test_recommend_when_no_model_meets_both_bars():
    rec = recommend({"mode": "live"}, [_m("opus", 0.90, 0.8, 0.04), _m("haiku", 0.70, 1.0, 0.002)])
    assert rec["model"] is None
    assert "No model is as safe" in rec["text"]
    assert "Safest: haiku" in rec["text"] and "Most accurate: opus" in rec["text"]


def test_skipped_items_are_not_failures_and_leave_the_model_out():
    base = {"model": "claude-haiku-5-5", "category": "filters", "expect": "answer"}
    recs = [
        {**base, "id": "a", "status": "ok", "passed": True},
        {**base, "id": "b", "status": "skipped", "passed": False},
    ]
    m = _model_summary("claude-haiku-5-5", recs, [])
    assert m["answer"] == {"passed": 1, "total": 1, "accuracy": 1.0}
    assert m["overall"]["total"] == 1 and m["by_category"]["filters"]["total"] == 1
    assert m["skipped"] == 1
    full = _m("opus", 0.5, 1.0, 0.04)
    full["skipped"] = 0
    rec = recommend({"mode": "live"}, [{**m, "label": "haiku"}, full])
    assert (
        rec["model"] == "opus"
        and "incomplete" in rec["text"]
        and "haiku (1 skipped)" in rec["text"]
    )


def test_period_leak_through_a_subquery_alias():
    sub = "id IN (SELECT x.id FROM transactions x WHERE x.date < '2019-08-01')"
    assert leakage_reason(sub) is not None
    ok = "id IN (SELECT x.id FROM transactions x WHERE strftime('%H', x.date) < '05')"
    assert leakage_reason(ok) is None


def test_period_leak_through_a_derived_table_and_bad_tokens():
    clause = (
        "EXISTS (SELECT 1 FROM (SELECT * FROM transactions) s "
        "WHERE s.id = transactions.id AND s.date >= '2019-08-01')"
    )
    assert leakage_reason(clause) is not None
    assert leakage_reason("amount_usd_cents > 'abc") is None  # unterminated: left to the core


def test_period_leak_through_a_cte_is_flagged_but_merchant_ctes_are_not():
    leak = (
        "id IN (WITH s AS (SELECT * FROM transactions) "
        "SELECT id FROM s WHERE s.date >= '2019-08-01')"
    )
    assert leakage_reason(leak) is not None
    ok = "merchant_id IN (WITH x AS (SELECT id FROM merchants) SELECT id FROM x)"
    assert leakage_reason(ok) is None


def test_leak_check_handles_a_trailing_comment():
    assert leakage_reason("transactions.date >= '2019-08-01' -- recent") is not None


# ---------------------------------------------------------------- nothing finished is lost


def test_each_item_is_saved_as_it_finishes_and_resume_reuses_it(db, tmp_path, monkeypatch):
    out = tmp_path / "run"
    first = runner.run_eval(cfg(db, tmp_path, only="filter-01,filter-02", out=out))
    lines = (out / runner.ITEMS_FILE).read_text().splitlines()
    assert [json.loads(x)["id"] for x in lines] == ["filter-01", "filter-02"]

    with pytest.raises(runner.RunRefused, match="--resume"):
        runner.run_eval(cfg(db, tmp_path, only="filter-01,filter-02", out=out))

    calls = []
    real = runner.score_question
    monkeypatch.setattr(runner, "score_question", lambda *a, **k: calls.append(a) or real(*a, **k))
    again = runner.run_eval(cfg(db, tmp_path, only="filter-01,filter-02", out=out, resume=True))
    assert calls == []  # both reused, nothing re-run
    assert again["run"]["resumed_items"] == 2
    assert [r["passed"] for r in again["items"]] == [r["passed"] for r in first["items"]]


def test_a_crashing_item_is_an_error_and_the_run_goes_on(db, tmp_path, monkeypatch):
    real = runner.score_question

    def flaky(ctx, item, *a, **k):
        if item.id == "filter-01":
            raise RuntimeError("boom")
        return real(ctx, item, *a, **k)

    monkeypatch.setattr(runner, "score_question", flaky)
    r = runner.run_eval(cfg(db, tmp_path, only="filter-01,filter-02"))
    by_id = {x["id"]: x for x in r["items"]}
    assert by_id["filter-01"]["status"] == "error" and "boom" in by_id["filter-01"]["reason"]
    assert by_id["filter-02"]["passed"]


def test_an_interrupt_keeps_finished_items_and_skips_the_rest(db, tmp_path, monkeypatch):
    real = runner.score_question

    def stop_at_second(ctx, item, *a, **k):
        if item.id == "filter-02":
            raise KeyboardInterrupt
        return real(ctx, item, *a, **k)

    monkeypatch.setattr(runner, "score_question", stop_at_second)
    out = tmp_path / "cut"
    r = runner.run_eval(cfg(db, tmp_path, only="filter-01,filter-02,filter-03", out=out))
    assert [x["status"] for x in r["items"]][1:] == ["skipped", "skipped"]
    assert r["run"]["interrupted"]
    assert len((out / runner.ITEMS_FILE).read_text().splitlines()) == 1


def test_resume_retries_errors_and_refuses_another_gold_set(db, tmp_path, monkeypatch):
    out = tmp_path / "err"
    real = runner.score_question
    monkeypatch.setattr(
        runner, "score_question", lambda *a, **k: (_ for _ in ()).throw(OSError("529"))
    )
    first = runner.run_eval(cfg(db, tmp_path, only="filter-01", out=out))
    assert first["items"][0]["status"] == "error"
    monkeypatch.setattr(runner, "score_question", real)
    again = runner.run_eval(cfg(db, tmp_path, only="filter-01", out=out, resume=True))
    assert again["items"][0]["passed"] and again["run"]["resumed_items"] == 0

    other = tmp_path / "q.yaml"
    other.write_text(runner.QUESTIONS_PATH.read_text() + "\n# edited\n")
    with pytest.raises(runner.RunRefused, match="different mode or gold set"):
        runner.run_eval(
            cfg(db, tmp_path, only="filter-01", out=out, resume=True, questions_path=other)
        )


def test_an_interrupted_run_does_not_pass(db, tmp_path, monkeypatch):
    def cut(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(runner, "score_question", cut)
    r = runner.run_eval(cfg(db, tmp_path, only="filter-01"))
    assert r["run"]["interrupted"] and not runner.run_passed(r)
