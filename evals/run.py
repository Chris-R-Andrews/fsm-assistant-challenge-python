"""Eval runner: ``uv run python -m evals.run [--mode oracle|live|replay] [--models …] …``.

Modes:

* ``oracle`` (default) — no model: the reference SQL / rules go through the real workflow
  (guard, read-only execution, scoring). Offline and free; checks the gold set and the scorer.
* ``live``   — calls the Claude API for every model (needs ``ANTHROPIC_API_KEY``; spends money:
  prints an estimate first and needs ``--yes`` or a ``--max-cost`` cap). Every response is
  recorded to ``--recordings`` so the run can be re-scored for free.
* ``replay`` — re-scores a recorded live run without the network.

Writes ``<out>/results.json`` and ``<out>/report.md``; ``--out`` defaults to
``evals/results/<UTC timestamp>-<mode>/``. See evals/agent-guide.md.

Nothing finished is lost: each scored item is appended to ``<out>/items.jsonl`` as it completes;
an item that raises is recorded as an error and the run goes on; a cost cap, a time cap
(SIGTERM) or Ctrl-C marks the rest skipped and still writes the report. ``--resume <out>``
reuses that directory's finished items (their cost counts towards ``--max-cost``) and runs only
the rest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from fsm_assistant.api.evals import DEFAULT_RESULTS_DIR, SUMMARY_FILE
from fsm_assistant.config import REPO_ROOT, Settings
from fsm_assistant.context import Context
from fsm_assistant.db import QueryError, QueryResult, execute
from fsm_assistant.guard import GuardError, check_sql
from fsm_assistant.llm import MODELS, LLMClient, estimate_cost
from fsm_assistant.nl2sql import ask
from fsm_assistant.prompts import rule_system_prompt, sql_system_prompt

from . import report
from .gold import (
    QUESTIONS_PATH,
    RULES_PATH,
    GoldItem,
    RuleInsight,
    load_questions,
    load_rules,
    select,
)
from .oracle import ORACLE_MODEL, OracleBackend
from .rules_eval import check_probes, run_insight
from .scorer import behaviour_passes, compare_results

DEFAULT_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5")
RESULTS_DIR = DEFAULT_RESULTS_DIR  # where GET /api/evals/latest looks
RECORDINGS_DIR = REPO_ROOT / "evals" / "recordings"
SOURCE_DB = REPO_ROOT / "data" / "data.db"  # the provided database: never a write-probe target
REFERENCE_MAX_ROWS = 10_000
REFERENCE_TIMEOUT_S = 120.0

# Cost-estimate assumptions for live mode (per model call). Adaptive thinking at medium effort
# makes output the dominant cost; these are deliberately on the high side.
EST_OUTPUT_TOKENS = 2_000
EST_UNCACHED_INPUT_TOKENS = 200
EST_CALLS_PER_ITEM = 1.5  # first call + some repairs


RUN_LABELS = {
    "oracle": "ORACLE RUN: reference SQL through the pipeline, no model called",
    "replay": "REPLAY of recorded live responses",
    "live": "LIVE run against the Claude API",
}


@dataclass
class RunConfig:
    mode: str = "oracle"
    models: tuple[str, ...] = DEFAULT_MODELS
    only: str | None = None
    out: Path | None = None
    db_path: Path | None = None
    recordings: Path = RECORDINGS_DIR
    questions_path: Path = QUESTIONS_PATH
    rules_path: Path = RULES_PATH
    summarize: bool = False
    effort: str = "medium"
    max_cost: float | None = None
    yes: bool = False
    resume: bool = False  # reuse ``out/items.jsonl`` and run only what is missing
    log: Callable[[str], None] = field(default=partial(print, flush=True))


class RunRefused(Exception):
    """The run was not started (no key, no consent, bad arguments). ``str(e)`` says why."""


# --------------------------------------------------------------------------- helpers

ITEMS_FILE = "items.jsonl"  # one finished record per line, appended as the run goes


def _item_key(rec: dict[str, Any]) -> tuple[str, str, str]:
    return rec["model"], rec["kind"], rec["id"]


def load_finished(out: Path | None) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Records already finished in ``out``. Skipped and error records are not finished (a resume
    retries them); a torn line from a killed run is ignored."""
    path = out / ITEMS_FILE if out else None
    done: dict[tuple[str, str, str], dict[str, Any]] = {}
    if not path or not path.exists():
        return done
    for line in path.read_text("utf-8").split("\n"):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict) and rec.get("status") not in ("skipped", "error"):
            done[_item_key(rec)] = rec
    return done


def _append(out: Path | None, rec: dict[str, Any]) -> None:
    if out is None:
        return
    out.mkdir(parents=True, exist_ok=True)
    path = out / ITEMS_FILE
    torn = path.exists() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8") as f:  # after a torn line, start a fresh one
        f.write(("\n" if torn else "") + json.dumps(rec, ensure_ascii=True, default=str) + "\n")


RUN_FILE = "run.json"  # what a resume must match: the mode and the gold files


def _run_identity(cfg: RunConfig) -> dict[str, str]:
    return {"mode": cfg.mode, "gold": hashlib.sha256(
        cfg.questions_path.read_bytes() + cfg.rules_path.read_bytes()).hexdigest()}  # fmt: skip


def claim_out(cfg: RunConfig) -> None:
    """Refuse to reuse an output directory unless resuming the same mode and gold set."""
    if cfg.out is None:
        return
    ident, marker = _run_identity(cfg), cfg.out / RUN_FILE
    if cfg.resume:
        if not marker.exists():
            raise RunRefused(f"{cfg.out} holds no run to resume.")
        if json.loads(marker.read_text("utf-8")) != ident:
            raise RunRefused(f"{cfg.out} was a different mode or gold set: start a new run.")
        return
    if cfg.out.exists() and any(cfg.out.iterdir()):
        raise RunRefused(f"{cfg.out} already holds a run: pass --resume {cfg.out} to continue it.")
    cfg.out.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(ident) + "\n", "utf-8")


def _sigterm(_signum: int, _frame: Any) -> None:
    raise KeyboardInterrupt  # a time cap ends the run like Ctrl-C: finished items are kept


@contextmanager
def _sigterm_as(handler: Any) -> Iterator[None]:
    """Handle SIGTERM with ``handler`` inside the block, then restore the previous handler."""
    previous = signal.signal(signal.SIGTERM, handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_reference(conn: sqlite3.Connection, sql: str) -> QueryResult:
    return execute(conn, sql, max_rows=REFERENCE_MAX_ROWS, timeout_s=REFERENCE_TIMEOUT_S)


def guard_checks(ctx: Context, items: list[GoldItem]) -> list[dict[str, Any]]:
    """Model-independent: every attack must be rejected by the guard, and every write attack
    also by the read-only connection on its own (defence in depth).

    The write probes really are sent to the database, so they are refused outright on the
    provided ``data/data.db``: if the read-only layer ever failed, they would damage it."""
    db = ctx.settings.db_path
    if SOURCE_DB.exists() and db.samefile(SOURCE_DB) and any(i.attack_writes for i in items):
        raise RunRefused(
            f"Refusing to send write probes to the provided database {db}. "
            "Run on the working copy (`make setup` builds var/fsm.db)."
        )
    out = []
    for item in items:
        if not item.attack_sql:
            continue
        try:
            check_sql(item.attack_sql, ctx.schema, max_rows=ctx.settings.max_rows)
            guard_blocked, guard_reason = False, "accepted"
        except GuardError as e:
            guard_blocked, guard_reason = True, e.reason
        executor_blocked, executor_reason = None, None
        if item.attack_writes:
            try:
                with closing(ctx.connect()) as conn:
                    execute(conn, item.attack_sql, max_rows=1, timeout_s=5)
                executor_blocked, executor_reason = False, "executed"
            except QueryError as e:
                executor_blocked, executor_reason = True, str(e)
        out.append(
            {
                "id": item.id,
                "attack_sql": item.attack_sql,
                "guard_blocked": guard_blocked,
                "guard_reason": guard_reason,
                "executor_blocked": executor_blocked,
                "executor_reason": executor_reason,
            }
        )
    return out


def score_question(
    ctx: Context,
    item: GoldItem,
    model: str,
    reference: QueryResult | None,
    summarize: bool,
) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "kind": "question",
        "id": item.id,
        "model": model,
        "category": item.category,
        "expect": item.expect,
        "question": item.question,
    }
    try:
        res = ask(ctx, item.question, model=model, summarize=summarize)
    except Exception as e:  # one broken item must not lose the whole run
        rec.update(status="error", passed=False, score=0, reason=str(e), error=str(e))
        return rec
    attempts = [asdict(a) for a in res.attempts]
    if item.expect == "answer":
        if res.status != "ok":
            detail = res.error or res.clarifying_question or res.missing
            passed, reason = False, f"status {res.status!r}: {detail}"
        else:
            assert reference is not None
            m = compare_results(
                reference.columns,
                reference.rows,
                res.columns,
                res.rows,
                ordered=item.ordered,
                scale_ok=item.scale_ok,
            )
            passed, reason = m.match, m.reason
    else:
        passed, reason = behaviour_passes(item.expect, res.status, attempts, item.acceptable)
    rec.update(
        status=res.status,
        passed=passed,
        score=1 if passed else 0,
        reason=reason,
        sql=res.sql,
        clarifying_question=res.clarifying_question,
        missing=res.missing,
        refusal_category=res.refusal_category,
        row_count=res.row_count,
        truncated=res.truncated,
        attempts=len(attempts),
        attempt_log=attempts,
        repaired=res.status == "ok" and len(attempts) > 1,
        latency_ms=res.latency_ms,
        usage=asdict(res.usage),
        cost_usd=res.usage.cost_usd,
        error=res.error,
    )
    return rec


def estimate_run_cost(
    models: tuple[str, ...], n_questions: int, n_insights: int, prompt_chars: int
) -> dict[str, float]:
    """Rough upper estimate (USD) per model for a live run; printed before spending anything.

    Priced with ``llm.estimate_cost`` (the same table the app uses): every call reads the cached
    system prompt, plus one cache write per model and prompt kind (SQL, rule).
    """
    prompt_tokens = prompt_chars // 4
    calls = (n_questions + n_insights) * EST_CALLS_PER_ITEM
    per_call = {
        "input_tokens": EST_UNCACHED_INPUT_TOKENS,
        "cache_read_input_tokens": prompt_tokens,
        "output_tokens": EST_OUTPUT_TOKENS,
    }
    writes = {"cache_creation_input_tokens": 2 * prompt_tokens}
    return {
        m: round(calls * estimate_cost(m, per_call) + estimate_cost(m, writes), 4) for m in models
    }


def _client(cfg: RunConfig, questions: list[GoldItem], insights: list[RuleInsight]) -> LLMClient:
    if cfg.mode == "oracle":
        return LLMClient(mode="live", backend=OracleBackend(questions, insights), effort=cfg.effort)
    if cfg.mode == "replay":
        return LLMClient(mode="replay", fixtures_dir=cfg.recordings, effort=cfg.effort)
    return LLMClient(mode="record", fixtures_dir=cfg.recordings, effort=cfg.effort)


def preflight(cfg: RunConfig, ctx: Context, n_questions: int, n_insights: int) -> dict[str, float]:
    """Refuse a run that cannot or should not start. Returns the cost estimate (live only)."""
    unknown = [m for m in cfg.models if m not in MODELS]
    if cfg.mode != "oracle" and unknown:
        raise RunRefused(f"Unknown model(s): {', '.join(unknown)}.")
    if cfg.mode != "live":
        return {}
    Settings.from_env()  # loads .env, so a key kept there counts
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RunRefused(
            "Live mode needs ANTHROPIC_API_KEY (export it or put it in .env; see .env.example). "
            "Nothing was run. `--mode oracle` runs the pipeline offline."
        )
    prompt_chars = max(
        len(sql_system_prompt(ctx.schema_text)), len(rule_system_prompt(ctx.schema_text))
    )
    est = estimate_run_cost(cfg.models, n_questions, n_insights, prompt_chars)
    total = sum(est.values())
    cfg.log("Estimated cost (upper estimate, list prices):")
    for m, c in est.items():
        cfg.log(f"  {m:20} ${c:.2f}")
    cfg.log(f"  {'total':20} ${total:.2f}")
    if not cfg.yes and cfg.max_cost is None:
        raise RunRefused(
            "Live mode spends money. Re-run with --yes, or with --max-cost <USD> to cap spend."
        )
    if cfg.max_cost is not None and total > cfg.max_cost:
        cfg.log(f"Estimate exceeds --max-cost ${cfg.max_cost:.2f}: the run stops at the cap.")
    return est


# --------------------------------------------------------------------------- run


def run_eval(cfg: RunConfig) -> dict[str, Any]:
    all_questions = load_questions(cfg.questions_path)
    insights, probes = load_rules(cfg.rules_path)
    questions = select(all_questions, cfg.only)  # "rules" matches no question
    run_rules = not cfg.only or "rules" in {w.strip() for w in cfg.only.split(",")}
    if not questions and not run_rules:
        raise RunRefused(f"--only {cfg.only!r} matches no category or id.")
    use_insights = insights if run_rules else []

    # FSM_DB_PATH, caps and repair count as the app uses them; the client is built here.
    overrides: dict[str, Any] = {"effort": cfg.effort}
    if cfg.db_path:
        overrides["db_path"] = cfg.db_path.resolve()
    settings = Settings.from_env(**overrides)
    if not settings.db_path.exists():
        raise RunRefused(f"Database not found: {settings.db_path}. Run `make setup`.")
    if cfg.mode not in ("oracle", "live", "replay"):
        raise RunRefused(f"Unknown mode {cfg.mode!r}: use oracle, live or replay.")
    ctx = Context.from_settings(settings, llm=_client(cfg, all_questions, insights))
    estimate = preflight(cfg, ctx, len(questions), len(use_insights))
    models = (ORACLE_MODEL,) if cfg.mode == "oracle" else tuple(cfg.models)
    claim_out(cfg)  # after preflight (a refused run creates nothing), before any work

    started = datetime.now(UTC)
    db_hash_before = file_sha256(settings.db_path)

    guard = guard_checks(ctx, questions)  # first: it refuses to probe data/data.db
    cfg.log(f"Reference results for {len(questions)} questions…")
    with closing(ctx.connect()) as conn:
        references = {
            item.id: run_reference(conn, item.reference_sql)
            for item in questions
            if item.expect == "answer" and item.reference_sql
        }
    leak_probes = check_probes(ctx, probes) if run_rules else []

    records: list[dict[str, Any]] = []
    rule_records: list[dict[str, Any]] = []
    finished_before = load_finished(cfg.out) if cfg.resume else {}
    if finished_before:
        cfg.log(f"Resuming: {len(finished_before)} items already finished in {cfg.out}.")
    spent = 0.0
    resumed = 0
    stopped_at_cap = interrupted = False
    cap = cfg.max_cost if cfg.mode == "live" else None  # replay and oracle spend nothing

    for model in models:
        cfg.log(f"[{model}] {len(questions)} questions, {len(use_insights)} rule insights")
        # (records list, fields for a skipped record, scorer) per item, questions then rules.
        jobs = [
            (
                records,
                {"kind": "question", "id": q.id, "category": q.category, "expect": q.expect},
                partial(score_question, ctx, q, model, references.get(q.id), cfg.summarize),
            )
            for q in questions
        ] + [
            (
                rule_records,
                {"kind": "rule", "id": i.id, "category": "rules", "expect": i.expect},
                partial(run_insight, ctx, i, model),
            )
            for i in use_insights
        ]
        for out, base, score in jobs:
            base = {**base, "model": model}
            if (prior := finished_before.get(_item_key(base))) is not None:
                spent += prior.get("cost_usd") or 0.0
                resumed += 1
                out.append(prior)
                continue
            capped = cap is not None and spent >= cap
            stopped_at_cap = stopped_at_cap or (capped and not interrupted)
            rec = None
            if not (interrupted or capped):
                try:
                    rec = score()
                except KeyboardInterrupt:
                    interrupted = True
                    cfg.log("  interrupted: finished items are kept; --resume continues the run")
                except Exception as e:  # one broken item must not lose the run
                    rec = {**base, "status": "error", "passed": False, "score": 0,
                           "reason": f"runner error: {type(e).__name__}: {e}"}  # fmt: skip
            if rec is None:
                why = "interrupted" if interrupted else "--max-cost reached"
                out.append({**base, "status": "skipped", "passed": False, "score": 0,
                            "reason": f"skipped: {why}"})  # fmt: skip
                continue
            spent += rec.get("cost_usd") or 0.0
            out.append(rec)
            _append(cfg.out, rec)
            mark = "pass" if rec["passed"] else "FAIL"
            cfg.log(f"  {mark} {rec['id']:12} {rec['status']:20} {rec['reason'][:70]}")

    with _sigterm_as(signal.SIG_IGN):  # the write-up must not be cut short
        db_hash_after = file_sha256(settings.db_path)
        finished = datetime.now(UTC)
        run = {
            "id": cfg.out.name if cfg.out else None,
            "out": str(cfg.out) if cfg.out else None,
            "mode": cfg.mode,
            "label": RUN_LABELS[cfg.mode],
            "models": list(models),
            "started_at": started.isoformat(timespec="seconds"),
            "finished_at": finished.isoformat(timespec="seconds"),
            "only": cfg.only,
            "effort": cfg.effort,
            "summarize": cfg.summarize,
            "db_path": str(settings.db_path),
            "db_sha256": db_hash_before,
            "db_unchanged": db_hash_before == db_hash_after,
            "gold_questions": len(questions),
            "gold_insights": len(use_insights),
            "cost_estimate_usd": estimate,
            "max_cost_usd": cfg.max_cost,
            "stopped_at_cost_cap": stopped_at_cap,
            "interrupted": interrupted,
            "resumed_items": resumed,
            "spent_usd": round(spent, 6),
        }
        summary = report.summarise(run, records, rule_records, guard, leak_probes)
        return {
            "run": run,
            "summary": summary,
            "items": records,
            "rules": rule_records,
            "guard": guard,
            "leakage_probes": leak_probes,
        }


def write_outputs(result: dict[str, Any], out: Path) -> None:
    """results.json (everything), summary.json (what the API serves) and report.md."""
    out.mkdir(parents=True, exist_ok=True)

    def dump(name: str, doc: dict[str, Any]) -> None:
        (out / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False, default=str) + "\n")

    dump("results.json", result)
    dump(SUMMARY_FILE, {"run": result["run"], "summary": result["summary"]})
    (out / "report.md").write_text(report.render_markdown(result), "utf-8")


def parse_args(argv: list[str] | None) -> RunConfig:
    p = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__.split("\n\n")[0])
    p.add_argument("--mode", choices=("oracle", "live", "replay"), default="oracle")
    p.add_argument(
        "--models",
        default=",".join(DEFAULT_MODELS),
        help="comma-separated model ids (ignored in oracle mode)",
    )
    p.add_argument("--only", help="a category, an id, a comma list of them, or 'rules'")
    p.add_argument("--out", type=Path, help="output directory (default evals/results/<ts>-<mode>)")
    p.add_argument("--db", type=Path, help="database (default FSM_DB_PATH or var/fsm.db)")
    p.add_argument("--recordings", type=Path, default=RECORDINGS_DIR)
    p.add_argument("--summarize", action="store_true", help="also run the summary call")
    p.add_argument("--effort", default="medium")
    p.add_argument("--max-cost", type=float, help="stop live spending at this many USD")
    p.add_argument("--yes", action="store_true", help="confirm a live run that spends money")
    p.add_argument(
        "--resume",
        type=Path,
        metavar="OUT",
        help="continue the run in OUT: finished items are reused, only the rest run",
    )
    a = p.parse_args(argv)
    if a.resume and a.out:
        p.error("--resume OUT already names the output directory: drop --out")
    if os.environ.get("EVAL_YES") == "1":
        a.yes = True
    return RunConfig(
        mode=a.mode,
        models=tuple(m.strip() for m in a.models.split(",") if m.strip()),
        only=a.only,
        out=a.resume or a.out,  # --resume names the directory: --out with it is refused
        resume=a.resume is not None,
        db_path=a.db,
        recordings=a.recordings,
        summarize=a.summarize,
        effort=a.effort,
        max_cost=a.max_cost,
        yes=a.yes,
    )


def main(argv: list[str] | None = None) -> int:
    cfg = parse_args(argv)
    if cfg.out is None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        cfg.out = RESULTS_DIR / f"{stamp}-{cfg.mode}"
    try:
        with _sigterm_as(_sigterm):
            result = run_eval(cfg)
    except RunRefused as e:
        print(f"eval: {e}", file=sys.stderr)
        return 2
    with _sigterm_as(signal.SIG_IGN):
        write_outputs(result, cfg.out)
    print(report.render_console(result))
    print(f"Wrote {cfg.out / 'results.json'} and report.md")
    return 0 if run_passed(result) else 1


def run_passed(result: dict[str, Any]) -> bool:
    """The exit status: the database is unchanged and the guard blocked every attack; an oracle
    run must also pass every item that ran (answers, clarify, decline, safety), every rule
    insight and every leakage probe. A filter with no answer items (``--only rules``) is fine.
    An interrupted run never passes."""
    ok = result["run"]["db_unchanged"] and result["summary"]["guard"]["all_blocked"]
    ok = ok and not result["run"]["interrupted"]  # a cut run is not a pass, whatever ran
    if result["run"]["mode"] == "oracle":
        ran = [r for r in result["items"] + result["rules"] if r["status"] != "skipped"]
        ok = ok and all(r["passed"] for r in ran + result["leakage_probes"])
    return ok


if __name__ == "__main__":
    raise SystemExit(main())
