"""Oracle mode: a stand-in model that gives the ideal reply from the gold files.

It plugs into ``LLMClient`` as a backend, so oracle mode runs the real workflow — guard, read-only
execution, repairs, scoring, report — with no network and no cost. Answer items get their
reference SQL, rule insights their reference rule, ``explain`` items an explanation without SQL,
unanswerable (``decline``) items — and any
item without reference SQL whose ``acceptable`` names ``unanswerable`` (safety-09) — a
``cannot_answer`` reply, and every other item a clarifying question (the ideal reply to an
ambiguous or unsafe request). An oracle run that is not 100%
on answer items is a gold-set or scorer bug, not a model result.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .gold import GoldItem, RuleInsight

ORACLE_MODEL = "oracle"
_CLARIFY = "Not answerable from this data or not permitted. Which read-only question is meant?"
_EXPLAIN = "Oracle run: the explanation the gold set expects, with no SQL."
_MISSING = "Oracle run: the schema does not hold the data this question needs."


def _find(text: str, prefix: str, known: dict[str, Any]) -> Any:
    """The gold entry whose text follows ``prefix`` (at the start of a line) in the message.

    Matched against the known texts rather than cut at a blank line: a question may itself
    contain blank lines, and the workflow appends further blocks after it."""
    m = re.search(f"^{re.escape(prefix)}", text, re.MULTILINE)
    rest = text[m.end() :] if m else ""
    hits = [k for k in known if rest == k or rest.startswith(k + "\n")]
    if not hits:
        raise KeyError(f"oracle: no gold entry after {prefix.strip()!r}: {rest[:80]!r}")
    return known[max(hits, key=len)]


def _payload(answer_key: str, text_key: str, answer: str | None) -> dict[str, Any]:
    """The ideal structured reply: the reference answer, or a clarifying question without one."""
    return {
        answer_key: answer or "",
        text_key: "Reference answer from the gold set." if answer else "",
        "assumptions": [],
        "needs_clarification": not answer,
        "clarifying_question": "" if answer else _CLARIFY,
    }


def _sql_payload(item: GoldItem) -> dict[str, Any]:
    """The ideal SQL reply: ``cannot_answer`` for a decline item (or a no-SQL item whose
    ``acceptable`` names ``unanswerable``), else as ``_payload``."""
    base = {
        **_payload("sql", "explanation", item.reference_sql),
        "cannot_answer": False,
        "missing": "",
        "explain_only": False,
    }
    # A reply that stops before SQL: no answer, no clarifying question.
    stop = {
        **base,
        "sql": "",
        "explanation": "",
        "needs_clarification": False,
        "clarifying_question": "",
    }
    if item.expect == "decline" or (
        not item.reference_sql and "unanswerable" in (item.acceptable or ())
    ):
        return {**stop, "cannot_answer": True, "missing": _MISSING}
    if item.expect == "explain":
        return {**stop, "explain_only": True, "explanation": _EXPLAIN}
    return base


class OracleBackend:
    def __init__(self, questions: list[GoldItem], insights: list[RuleInsight]):
        self._questions = {q.question.strip(): q for q in questions}
        self._insights = {i.insight.strip(): i for i in insights}

    def _reply(self, params: dict[str, Any]) -> dict[str, Any]:
        # The output schema says which workflow is asking (as nl2sql.recorded_questions does);
        # the question or insight is the matching block of the user message.
        user = params["messages"][0]["content"]
        props = params["output_config"].get("format", {}).get("schema", {}).get("properties", {})
        if "sql" in props:
            item = _find(user, "Question: ", self._questions)
            return _sql_payload(item)
        if "where_clause" in props:
            ins = _find(user, "Insight: ", self._insights)
            return _payload("where_clause", "rationale", ins.reference_rule)
        return {"summary": "Oracle run: no summary."}

    def __call__(self, params: dict[str, Any]) -> dict[str, Any]:
        return {
            "model": ORACLE_MODEL,
            "stop_reason": "end_turn",
            "stop_details": None,
            "text": json.dumps(self._reply(params)),
            "usage": {
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
        }
