"""Fraud rules: validate a WHERE clause, score it on a time split, and propose one with the LLM.

A rule is a boolean SQL expression over ``transactions`` — what would go after ``WHERE`` in
``SELECT * FROM transactions WHERE <rule>``.

Scoring (per window, discovery then holdout):

* ``alerts``            rows the rule flags (labelled or not)
* ``labelled_alerts``   flagged rows that have a fraud_labels row; ``unlabelled_alerts`` the rest
* ``fraud_caught``      flagged rows labelled fraud
* ``precision``         fraud_caught / labelled_alerts   (unlabelled excluded — they are unknown)
* ``recall``            fraud_caught / all labelled fraud in the window
* ``base_rate``         labelled fraud / labelled rows in the window
* ``lift``              precision / base_rate
* ``alert_rate``        alerts / all rows in the window; ``alerts_per_day`` alerts / days

A rule found on the discovery window (Jan–Jul 2019) is judged on the holdout (Aug–Oct 2019);
a big drop from discovery to holdout is the overfitting signal.
"""

from __future__ import annotations

import re
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import sqlglot
from sqlglot import exp

from . import prompts
from .context import Context
from .db import QueryError, QueryTimeout, execute
from .guard import DIALECT, GuardError, check_sql
from .llm import Usage, as_text, as_text_list
from .schema import DISCOVERY_WINDOW, HOLDOUT_WINDOW

WINDOWS = {"discovery": DISCOVERY_WINDOW, "holdout": HOLDOUT_WINDOW}
SAMPLE_ROWS = 10


class RuleError(Exception):
    """The rule is not a valid, safe WHERE clause over transactions."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class WindowScore:
    name: str
    start: str
    end_exclusive: str
    transactions: int
    labelled: int
    fraud: int
    alerts: int
    labelled_alerts: int
    unlabelled_alerts: int
    fraud_caught: int
    precision: float | None
    recall: float | None
    base_rate: float | None
    lift: float | None
    alert_rate: float | None
    alerts_per_day: float


@dataclass
class RuleEvaluation:
    where_clause: str
    windows: list[WindowScore]
    sample_columns: list[str] = field(default_factory=list)
    sample_rows: list[list[Any]] = field(default_factory=list)  # flagged rows, holdout window
    query_ms: float = 0.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class RuleProposal:
    status: str  # "ok" | "needs_clarification" | "failed" | "refused"
    insight: str
    model: str
    where_clause: str | None = None
    rationale: str = ""
    assumptions: list[str] = field(default_factory=list)
    clarifying_question: str | None = None
    evaluation: RuleEvaluation | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    refusal_category: str | None = None
    usage: Usage = field(default_factory=Usage)
    latency_ms: float = 0.0
    replayed: bool = False


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 6) if den else None


_LEADING_WHERE = re.compile(r"^\s*WHERE\b", re.IGNORECASE)


def normalise_clause(clause: str | None) -> str:
    """Trim the clause and drop a leading ``WHERE`` keyword and trailing semicolons."""
    text = _LEADING_WHERE.sub("", clause or "", count=1)
    return text.strip().rstrip(";").strip()


def validate_rule(ctx: Context, clause: str) -> str:
    """Return the clause re-rendered from its parse tree, or raise ``RuleError``.

    The result is what scoring runs. It is never the caller's raw text: text such as
    ``1=1) OR (1=1`` parses as a valid condition inside the wrapper's parentheses, but pasted
    raw into a larger query it would close those parentheses early and escape the date window.
    """
    text = normalise_clause(clause)
    if not text:
        raise RuleError("Rule is empty.")
    # Newlines around the clause so a trailing ``--`` comment cannot swallow the ``)``.
    wrapped = f"SELECT transactions.id FROM transactions WHERE (\n{text}\n)"
    try:
        check_sql(wrapped, ctx.schema, max_rows=1)
    except GuardError as e:
        raise RuleError(e.reason) from e

    tree = sqlglot.parse_one(wrapped, read=DIALECT)
    # The wrapper must survive intact: one SELECT from transactions, nothing appended after the
    # clause (a stray ")" plus UNION/ORDER BY/LIMIT would otherwise smuggle in a new query).
    if not isinstance(tree, exp.Select):
        raise RuleError("Rule must be a single boolean condition, not a query.")
    if any(tree.args.get(k) for k in ("group", "having", "order", "limit", "offset", "joins")):
        raise RuleError("Rule must be a single boolean condition (no GROUP, ORDER, LIMIT or JOIN).")
    from_node = tree.args.get("from_") or tree.args.get(
        "from"
    )  # key renamed across sqlglot versions
    from_tables = [t.name.lower() for t in from_node.find_all(exp.Table)] if from_node else []
    if from_tables != ["transactions"]:
        raise RuleError("Rule must filter the transactions table only.")
    for table in tree.find_all(exp.Table):
        if table.name.lower() == "fraud_labels":
            raise RuleError(
                "Rules cannot reference fraud_labels: the label is unavailable to a deployed rule."
            )
    condition = tree.args["where"].this
    if isinstance(condition, exp.Paren):  # the wrapper's own parentheses
        condition = condition.this
    return condition.sql(dialect=DIALECT, comments=False)


# Window totals depend only on the database file, so they are computed once per file version.
_TOTALS_CACHE: dict[tuple[str, int, str, str], tuple[int, int, int]] = {}


def _window_totals(
    ctx: Context, conn, start: str, end: str, timeout_s: float | None = None
) -> tuple[int, int, int]:
    path = ctx.settings.db_path.resolve()
    key = (str(path), path.stat().st_mtime_ns, start, end)
    if key not in _TOTALS_CACHE:
        cap = ctx.settings.rule_timeout_s if timeout_s is None else timeout_s
        _TOTALS_CACHE[key] = _query_window_totals(conn, start, end, cap)
    return _TOTALS_CACHE[key]


def warm_window_totals(ctx: Context) -> None:
    """Compute and cache the per-window totals (and the overall base rate) once, up front."""
    with closing(ctx.connect()) as conn:
        for start, end in WINDOWS.values():
            _window_totals(ctx, conn, start, end)
    overall_base_rate(ctx)


_OVERALL_CACHE: dict[tuple[str, int], float | None] = {}


def overall_base_rate(ctx: Context) -> float | None:
    """Overall labelled fraud rate (a fraction) over every row of ``fraud_labels``; cached."""
    path = ctx.settings.db_path.resolve()
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _OVERALL_CACHE:
        with closing(ctx.connect()) as conn:
            qr = execute(
                conn,
                "SELECT COALESCE(SUM(is_fraud = 1), 0), COUNT(*) FROM fraud_labels",
                max_rows=1,
                timeout_s=ctx.settings.rule_timeout_s,
            )
        fraud, labelled = qr.rows[0]
        _OVERALL_CACHE[key] = _ratio(int(fraud), int(labelled))
    return _OVERALL_CACHE[key]


def base_rates(ctx: Context) -> dict[str, float | None]:
    """``base_rate`` (overall) plus the discovery and holdout window rates, all fractions."""
    out: dict[str, float | None] = {"base_rate": overall_base_rate(ctx)}
    with closing(ctx.connect()) as conn:
        for name, (start, end) in WINDOWS.items():
            _, labelled, fraud = _window_totals(ctx, conn, start, end)
            out[f"{name}_base_rate"] = _ratio(fraud, labelled)
    return out


def _query_window_totals(conn, start: str, end: str, timeout_s: float) -> tuple[int, int, int]:
    qr = execute(
        conn,
        """
        SELECT COUNT(*),
               COUNT(f.transaction_id),
               COALESCE(SUM(f.is_fraud = 1), 0)
        FROM transactions
        LEFT JOIN fraud_labels AS f ON f.transaction_id = CAST(transactions.id AS TEXT)
        WHERE transactions.date >= ? AND transactions.date < ?
        """,
        (start, end),
        max_rows=1,
        timeout_s=timeout_s,
    )
    total, labelled, fraud = qr.rows[0]
    return int(total), int(labelled), int(fraud)


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def evaluate_rule(ctx: Context, clause: str) -> RuleEvaluation:
    """Score a rule on the discovery and holdout windows. Raises ``RuleError``."""
    text = validate_rule(ctx, clause)
    budget = ctx.settings.rule_timeout_s
    started = time.monotonic()
    windows: list[WindowScore] = []
    warnings: list[str] = []

    def remaining() -> float:
        # One budget for all three scoring queries, not a cap per query (T-51).
        left = budget - (time.monotonic() - started)
        if left <= 0:
            raise QueryTimeout("budget spent")
        return left

    try:
        with closing(ctx.connect()) as conn:
            for name, (start, end) in WINDOWS.items():
                total, labelled, fraud = _window_totals(ctx, conn, start, end, remaining())
                qr = execute(
                    conn,
                    f"""
                    SELECT COUNT(*),
                           COUNT(f.transaction_id),
                           COALESCE(SUM(f.is_fraud = 1), 0)
                    FROM transactions
                    LEFT JOIN fraud_labels AS f
                      ON f.transaction_id = CAST(transactions.id AS TEXT)
                    WHERE transactions.date >= ? AND transactions.date < ?
                      AND ({text})
                    """,
                    (start, end),
                    max_rows=1,
                    timeout_s=remaining(),
                )
                alerts, labelled_alerts, caught = (int(v) for v in qr.rows[0])
                precision = _ratio(caught, labelled_alerts)
                base_rate = _ratio(fraud, labelled)
                lift = (
                    round(precision / base_rate, 4) if precision is not None and base_rate else None
                )
                windows.append(
                    WindowScore(
                        name=name,
                        start=start,
                        end_exclusive=end,
                        transactions=total,
                        labelled=labelled,
                        fraud=fraud,
                        alerts=alerts,
                        labelled_alerts=labelled_alerts,
                        unlabelled_alerts=alerts - labelled_alerts,
                        fraud_caught=caught,
                        precision=precision,
                        recall=_ratio(caught, fraud),
                        base_rate=base_rate,
                        lift=lift,
                        alert_rate=_ratio(alerts, total),
                        alerts_per_day=round(alerts / max(_days(start, end), 1), 2),
                    )
                )
            sample = execute(
                conn,
                f"""
                SELECT transactions.id, transactions.date, transactions.card_id,
                       ROUND(transactions.amount_usd_cents / 100.0, 2) AS amount_usd,
                       transactions.transaction_type, transactions.merchant_id,
                       transactions.errors, f.is_fraud
                FROM transactions
                LEFT JOIN fraud_labels AS f ON f.transaction_id = CAST(transactions.id AS TEXT)
                WHERE transactions.date >= ? AND transactions.date < ? AND ({text})
                ORDER BY transactions.date
                LIMIT {SAMPLE_ROWS}
                """,
                HOLDOUT_WINDOW,
                max_rows=SAMPLE_ROWS,
                timeout_s=remaining(),
            )
    except QueryTimeout as e:
        raise RuleError(f"Rule scoring exceeded its {budget:g}s time budget.") from e
    except QueryError as e:
        raise RuleError(f"SQLite error: {e}") from e

    disc, hold = windows
    for w in windows:
        if w.labelled_alerts < 30:
            warnings.append(
                f"Only {w.labelled_alerts} labelled alerts in {w.name}: precision is noisy."
            )
        if w.alerts and w.unlabelled_alerts / w.alerts > 0.5:
            warnings.append(
                f"{w.unlabelled_alerts} of {w.alerts} {w.name} alerts are unlabelled (unknown)."
            )
    if disc.precision and hold.precision is not None and hold.precision < 0.5 * disc.precision:
        warnings.append("Holdout precision is under half of discovery: the rule may be overfit.")

    return RuleEvaluation(
        where_clause=text,
        windows=windows,
        sample_columns=sample.columns,
        sample_rows=sample.rows,
        query_ms=round((time.monotonic() - started) * 1000, 1),
        warnings=warnings,
    )


def _rule_user_message(
    insight: str, context_sql: str | None, failures: list[tuple[str, str]]
) -> str:
    parts = [f"Insight: {insight.strip()}"]
    if context_sql:
        parts.append(f"The FSM found it with this query:\n{context_sql.strip()}")
    return "\n\n".join(parts) + prompts.failed_attempts_block(failures, "rule")


def propose_rule(
    ctx: Context,
    insight: str,
    *,
    model: str | None = None,
    context_sql: str | None = None,
) -> RuleProposal:
    """LLM drafts a WHERE clause from an insight; it is validated (with repairs) and scored."""
    started = time.monotonic()
    model = model or ctx.settings.model
    res = RuleProposal(status="failed", insight=insight, model=model)
    system = prompts.rule_system_prompt(ctx.schema_text)
    failures: list[tuple[str, str]] = []

    def done(status: str) -> RuleProposal:
        res.status = status
        res.latency_ms = round((time.monotonic() - started) * 1000, 1)
        return res

    for _ in range(1 + ctx.settings.max_repairs):
        out = ctx.llm.call(
            model=model,
            system=system,
            user=_rule_user_message(insight, context_sql, failures),
            schema=prompts.RULE_OUTPUT_SCHEMA,
        )
        res.usage = res.usage + out.usage
        res.replayed = res.replayed or out.replayed
        if out.refused:
            res.refusal_category = out.refusal_category
            res.error = "Request declined by the model."
            return done("refused")
        data = out.data
        if data is None:
            res.attempts.append({"where_clause": "", "error": "Model output is not valid JSON."})
            failures.append(("(no rule)", "Your output was not the required JSON object."))
            continue
        res.rationale = as_text(data.get("rationale"))
        res.assumptions = as_text_list(data.get("assumptions"))
        if data.get("needs_clarification"):
            res.clarifying_question = (
                as_text(data.get("clarifying_question"))
                or "Clarification needed: ambiguous insight."
            )
            return done("needs_clarification")
        raw = data.get("where_clause")
        if raw is not None and not isinstance(raw, str):
            error = "Model output field where_clause is not a string."
            res.attempts.append({"where_clause": as_text(raw), "error": error})
            failures.append((as_text(raw), "where_clause must be a string holding the condition."))
            continue
        clause = normalise_clause(raw)
        attempt: dict[str, Any] = {"where_clause": clause, "error": None}
        res.attempts.append(attempt)
        try:
            res.evaluation = evaluate_rule(ctx, clause)
        except RuleError as e:
            attempt["error"] = e.reason
            failures.append((clause, e.reason))
            continue
        res.where_clause = res.evaluation.where_clause
        return done("ok")

    last = res.attempts[-1]["error"] if res.attempts else "no rule produced"
    res.error = f"No valid rule after {len(res.attempts)} attempts. Last error: {last}"
    return done("failed")
