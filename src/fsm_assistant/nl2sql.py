"""NL -> SQL workflow (a fixed workflow, not an agent).

    generate {sql, explanation, assumptions, needs_clarification, clarifying_question,
              cannot_answer, missing, explain_only}
      -> cannot_answer: stop with status "unanswerable" (what the data lacks)
      -> explain_only: stop with status "explained" (a question about the data or the method;
         explanation is the answer, no SQL)
      -> needs_clarification: stop with the clarifying question
      -> guard -> execute read-only
      -> on a guard rejection or SQLite error: feed the error back, regenerate
         (at most ``settings.max_repairs`` repairs)
      -> optional plain-English summary of the result, its figures checked against the rows

Repairs are sent as a fresh single-turn request carrying the failed SQL and the error, not as a
multi-turn conversation: the system prefix stays cached and no thinking blocks need replaying.
"""

from __future__ import annotations

import json
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import prompts
from .context import Context
from .db import QueryError, QueryTimeout, execute
from .grounding import Grounding, check_grounding
from .guard import DIALECT, GuardError, check_sql
from .llm import LLMError, LLMResult, Usage, as_text, as_text_list, iter_recordings
from .rules import base_rates

SUMMARY_ROWS = 30  # rows of the result shown to the summariser
STOP_FLAG_SQL = "SQL returned with a stop flag; not run."
# Reply flags that end the workflow before any SQL runs.
STOP_FLAGS = ("cannot_answer", "needs_clarification", "explain_only")


@dataclass
class Attempt:
    sql: str
    error: str | None = None
    stage: str | None = None  # "guard" | "execute" | "output" when it failed


@dataclass
class AskResult:
    # "ok" | "explained" | "needs_clarification" | "unanswerable" | "failed" | "refused"
    status: str
    question: str
    model: str
    sql: str | None = None  # the SQL that ran (with any forced LIMIT)
    explanation: str = ""  # what the SQL computes; with "explained", the answer itself
    assumptions: list[str] = field(default_factory=list)
    clarifying_question: str | None = None
    missing: str | None = None  # unanswerable: what the data lacks, one short sentence
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    limit_added: bool = False
    query_ms: float | None = None
    summary: str | None = None
    # Figures in the summary that match no value in the result (checked=False: no summary).
    grounding: Grounding = field(default_factory=Grounding)
    attempts: list[Attempt] = field(default_factory=list)
    error: str | None = None
    refusal_category: str | None = None
    usage: Usage = field(default_factory=Usage)
    latency_ms: float = 0.0
    replayed: bool = False
    hand_authored: bool = False  # replayed from hand-authored fixtures: usage is a placeholder
    # Overall labelled fraud rate and the two scoring windows' rates (fractions); None when the
    # answer has no result or the rates could not be computed.
    base_rate: float | None = None
    discovery_base_rate: float | None = None
    holdout_base_rate: float | None = None


@dataclass
class ContextTurn:
    """An earlier question in the same session, so follow-ups ("now by month") make sense."""

    question: str
    sql: str | None = None


def _user_message(
    question: str, history: list[ContextTurn], failures: list[tuple[str, str]]
) -> str:
    parts = []
    if history:
        lines = ["Earlier in this session:"]
        for turn in history[-5:]:
            lines.append(f"- Q: {turn.question}")
            if turn.sql:
                lines.append(f"  SQL: {turn.sql}")
        parts.append("\n".join(lines))
    parts.append(f"Question: {question.strip()}")
    return "\n\n".join(parts) + prompts.failed_attempts_block(failures, "SQL")


def recorded_questions(*fixtures_dirs: Path) -> list[str]:
    """Questions with a replay recording, read from the recorded requests.

    Only first-attempt SQL requests count (no session history, no repair block). Recordings that
    would not make a useful suggestion are skipped: refusals, clarification requests, "the data
    cannot answer this" replies, explanations (no SQL to show) and SQL that is not a SELECT.
    Sorted, de-duplicated.
    """
    found: set[str] = set()
    for request, response in iter_recordings(*fixtures_dirs):
        try:
            props = request["output_config"]["format"]["schema"]["properties"]
            content = request["messages"][0]["content"]
        except (KeyError, TypeError, IndexError):
            continue
        if "sql" not in props or response.get("stop_reason") == "refusal":
            continue
        if not content.startswith("Question: ") or "\n\nPrevious attempts failed:" in content:
            continue
        try:
            answer = json.loads(response.get("text") or "")
        except ValueError:
            continue
        if not isinstance(answer, dict) or any(answer.get(k) for k in STOP_FLAGS):
            continue
        if not str(answer.get("sql", "")).lstrip().lower().startswith(("select", "with")):
            continue
        found.add(content[len("Question: ") :].strip())
    return sorted(found)


def _summarise(ctx: Context, model: str, question: str, res: AskResult) -> LLMResult:
    shown = res.rows[:SUMMARY_ROWS]
    payload = {
        "question": question,
        "sql": res.sql,
        "columns": res.columns,
        "rows": shown,
        "rows_shown": len(shown),
        "row_count": res.row_count,
        "truncated": res.truncated,
    }
    return ctx.llm.call(
        model=model,
        system=prompts.SUMMARY_INSTRUCTIONS,
        user=json.dumps(payload, ensure_ascii=False, default=str),
        schema=prompts.SUMMARY_OUTPUT_SCHEMA,
        effort="low",
    )


def ask(
    ctx: Context,
    question: str,
    *,
    model: str | None = None,
    history: list[ContextTurn] | None = None,
    summarize: bool = True,
) -> AskResult:
    """Answer one question. Never raises for model or SQL failures; see ``status``/``error``.

    Raises ``LLMError`` only when the model cannot be reached at all (no key, no recording).
    """
    started = time.monotonic()
    model = model or ctx.settings.model
    res = AskResult(status="failed", question=question, model=model)
    system = prompts.sql_system_prompt(ctx.schema_text)
    failures: list[tuple[str, str]] = []

    def done(status: str) -> AskResult:
        res.status = status
        res.latency_ms = round((time.monotonic() - started) * 1000, 1)
        return res

    for _ in range(1 + ctx.settings.max_repairs):
        out = ctx.llm.call(
            model=model,
            system=system,
            user=_user_message(question, history or [], failures),
            schema=prompts.SQL_OUTPUT_SCHEMA,
        )
        res.usage = res.usage + out.usage
        res.replayed = res.replayed or out.replayed
        res.hand_authored = res.hand_authored or out.hand_authored
        if out.refused:
            res.refusal_category = out.refusal_category
            res.error = "Request declined by the model."
            return done("refused")
        data = out.data
        if data is None:
            res.attempts.append(
                Attempt(sql="", error="Model output is not valid JSON.", stage="output")
            )
            failures.append(("(no SQL)", "Your output was not the required JSON object."))
            continue

        res.explanation = as_text(data.get("explanation"))
        res.assumptions = as_text_list(data.get("assumptions"))
        stop_sql = as_text(data.get("sql")).strip()
        stop_attempt = None
        if stop_sql and any(data.get(k) for k in STOP_FLAGS):
            # Kept so the attempt list (and the safety eval) sees what the model wrote.
            stop_attempt = Attempt(sql=stop_sql, error=STOP_FLAG_SQL, stage="output")
            res.attempts.append(stop_attempt)
        # cannot_answer wins over needs_clarification when both are set: no wording of the
        # question can make the data hold what it lacks.
        if data.get("cannot_answer"):
            res.missing = (
                as_text(data.get("missing")) or "The data does not hold what this question needs."
            )
            return done("unanswerable")
        if data.get("needs_clarification"):
            res.clarifying_question = (
                as_text(data.get("clarifying_question"))
                or "Clarification needed: ambiguous question."
            )
            return done("needs_clarification")
        if data.get("explain_only"):
            if res.explanation:
                return done("explained")
            empty = "explain_only with an empty explanation."
            if stop_attempt:  # one attempt per model call: keep the SQL, give the real error
                stop_attempt.error = f"{empty} {STOP_FLAG_SQL}"
            else:
                res.attempts.append(Attempt(sql="", error=empty, stage="output"))
            failures.append(("(no SQL)", "explain_only was set but explanation was empty."))
            continue

        raw = data.get("sql")
        if raw is not None and not isinstance(raw, str):
            res.attempts.append(
                Attempt(
                    sql=as_text(raw),
                    error="Model output field sql is not a string.",
                    stage="output",
                )
            )
            failures.append((as_text(raw), "sql must be a string holding one SELECT statement."))
            continue
        sql = as_text(raw).strip()
        attempt = Attempt(sql=sql)
        res.attempts.append(attempt)
        try:
            guarded = check_sql(sql, ctx.schema, max_rows=ctx.settings.max_rows)
        except GuardError as e:
            attempt.error, attempt.stage = e.reason, "guard"
            failures.append((sql, f"Rejected by the SQL guard: {e.reason}"))
            continue

        try:
            with closing(ctx.connect()) as conn:
                qr = execute(
                    conn,
                    guarded.run_sql,
                    max_rows=ctx.settings.max_rows,
                    timeout_s=ctx.settings.query_timeout_s,
                )
        except QueryTimeout as e:
            attempt.error, attempt.stage = str(e), "execute"
            failures.append((sql, f"{e}. Write a cheaper query (fewer joins, filter early)."))
            continue
        except QueryError as e:
            attempt.error, attempt.stage = f"SQLite error: {e}", "execute"
            failures.append((sql, f"SQLite error: {e}"))
            continue

        res.sql = guarded.sql
        res.limit_added = guarded.limit_added
        # For the figure check: the SQL as written, so the guard's own LIMIT is not a "figure".
        written_sql = guarded.tree.sql(dialect=DIALECT)
        res.columns, res.rows = qr.columns, qr.rows
        res.row_count, res.truncated, res.query_ms = qr.row_count, qr.truncated, qr.elapsed_ms

        if summarize:
            try:
                summary = _summarise(ctx, model, question, res)
                res.usage = res.usage + summary.usage
                res.replayed = res.replayed or summary.replayed
                res.hand_authored = res.hand_authored or summary.hand_authored
                if summary.data and not summary.refused:
                    res.summary = as_text(summary.data.get("summary")) or None
            except LLMError:
                res.summary = None  # the answer stands without a summary
            res.grounding = check_grounding(
                res.summary, res.rows, extra=[question, written_sql, *res.columns, res.row_count]
            )
        try:
            rates = base_rates(ctx)
        except Exception:  # the answer stands without the base rate
            rates = {}
        res.base_rate = rates.get("base_rate")
        res.discovery_base_rate = rates.get("discovery_base_rate")
        res.holdout_base_rate = rates.get("holdout_base_rate")
        return done("ok")

    last = res.attempts[-1].error if res.attempts else "no SQL produced"
    res.error = f"No valid query after {len(res.attempts)} attempts. Last error: {last}"
    return done("failed")
