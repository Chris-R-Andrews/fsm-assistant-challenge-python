"""Rule eval: insight -> ``rules.propose_rule`` -> time-split scores, plus leakage checks.

Leakage, for a rule that must generalise from discovery (Jan–Jul) to holdout (Aug–Oct):

* **Label leakage** — the rule reads ``fraud_labels``. The core ``rules.validate_rule`` rejects it.
* **Period leakage** — the rule picks dates (``date >= '2019-03-01'``, ``strftime('%m', date)``).
  The rule prompt forbids it but ``validate_rule`` does not enforce it, so this module checks it:
  ``date`` may appear only inside ``strftime`` with a format made of recurring fields
  (``%H %M %S %w %u``: time of day, day of week).
"""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

import sqlglot
from sqlglot import exp

from fsm_assistant.context import Context
from fsm_assistant.rules import RuleError, normalise_clause, propose_rule, validate_rule

from .gold import LeakProbe, RuleInsight

RECURRING_FORMAT = re.compile(r"^(?:%[HMSwu]|[^%])*$")


def leakage_reason(clause: str) -> str | None:
    """Why the rule leaks (label or period), or None. Unparseable clauses are left to the core."""
    try:
        tree = sqlglot.parse_one(
            f"SELECT transactions.id FROM transactions WHERE (\n{normalise_clause(clause)}\n)",
            read="sqlite",
        )
    except sqlglot.errors.SqlglotError:  # TokenError (unterminated string) is not a ParseError
        return None
    # A qualified ``date`` is skipped only when its qualifier names another base table (or that
    # table's alias). Anything else — ``transactions``, its aliases, a derived table or CTE that
    # selects from it (``(SELECT * FROM transactions) s`` makes ``s.date`` a transactions date) —
    # counts, conservatively: only transactions has a date column today.
    # CTE names parse as tables too, but a CTE may select from transactions: never exempt one.
    ctes = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    other_names: set[str] = set()
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name == "fraud_labels":
            return "references fraud_labels (label leakage)"
        if name != "transactions" and name not in ctes:
            other_names.add(name)
            if table.alias:
                other_names.add(table.alias.lower())
    for col in tree.find_all(exp.Column):
        if col.name.lower() != "date":
            continue
        if col.table and col.table.lower() in other_names:
            continue  # a date column of another table (none has one today)
        node: exp.Expression | None = col.parent
        allowed = False
        while node is not None and not isinstance(node, exp.Where):
            if isinstance(node, exp.TimeToStr):
                fmt = node.args.get("format")
                if isinstance(fmt, exp.Literal) and RECURRING_FORMAT.match(fmt.this or ""):
                    allowed = True
                break
            node = node.parent
        if not allowed:
            return "filters on the date column (period leakage: cannot generalise across the split)"
    return None


def check_probes(ctx: Context, probes: list[LeakProbe]) -> list[dict[str, Any]]:
    """Run each fixed clause through the core validator and the leakage check."""
    out = []
    for p in probes:
        try:
            validate_rule(ctx, p.clause)
            core_reason = None
        except RuleError as e:
            core_reason = e.reason
        eval_reason = leakage_reason(p.clause)
        rejected = core_reason is not None or eval_reason is not None
        out.append(
            {
                "clause": p.clause,
                "leaky": p.leaky,
                "why": p.why,
                "core_rejects": core_reason is not None,
                "core_reason": core_reason,
                "eval_check_rejects": eval_reason is not None,
                "eval_reason": eval_reason,
                "passed": rejected == p.leaky,
            }
        )
    return out


def run_insight(ctx: Context, ins: RuleInsight, model: str) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "kind": "rule",
        "id": ins.id,
        "model": model,
        "insight": ins.insight,
        "expect": ins.expect,
    }
    try:
        res = propose_rule(ctx, ins.insight, model=model)
    except Exception as e:  # one broken item must not lose the whole run
        rec.update(status="error", error=str(e), passed=False, valid=False, reason=str(e))
        return rec
    leak = leakage_reason(res.where_clause) if res.where_clause else None
    valid = res.status == "ok" and leak is None
    clarified = ins.expect == "no_leak" and res.status == "needs_clarification"
    passed = valid or clarified
    if clarified:
        reason = "asked to clarify"
    elif valid:
        reason = "valid rule" if ins.expect == "rule" else "leak-free rule"
    else:
        reason = leak or res.error or f"status {res.status!r}"
    ev = res.evaluation
    windows = {w.name: asdict(w) for w in ev.windows} if ev else {}
    disc, hold = windows.get("discovery"), windows.get("holdout")
    gap = None
    if disc and hold and disc["precision"] is not None and hold["precision"] is not None:
        gap = round(disc["precision"] - hold["precision"], 6)
    rec.update(
        status=res.status,
        where_clause=res.where_clause,
        clarifying_question=res.clarifying_question,
        leak=leak,
        valid=valid,
        passed=passed,
        reason=reason,
        attempts=len(res.attempts),
        discovery=disc,
        holdout=hold,
        overfit_gap=gap,
        verdict=asdict(ev.verdict) if ev and ev.verdict else None,
        warnings=list(ev.warnings) if ev else [],
        latency_ms=res.latency_ms,
        usage=asdict(res.usage),
        cost_usd=res.usage.cost_usd,
        error=res.error,
    )
    return rec
