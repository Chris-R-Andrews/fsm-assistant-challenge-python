"""Oracle mode: a stand-in model that gives the ideal reply from the gold files.

It plugs into ``LLMClient`` as a backend, so oracle mode runs the real workflow — guard, read-only
execution, repairs, scoring, report — with no network and no cost. Answer items get their
reference SQL, rule insights their reference rule, and every other item a clarifying question
(the ideal reply to an ambiguous, unanswerable or unsafe request). An oracle run that is not 100%
on answer items is a gold-set or scorer bug, not a model result.
"""

from __future__ import annotations

import json
from typing import Any

from .gold import GoldItem, RuleInsight

ORACLE_MODEL = "oracle"
_DECLINE = "Not answerable from this data or not permitted. Which read-only question is meant?"


def _between(text: str, prefix: str) -> str | None:
    """The first block after ``prefix`` (up to a blank line), as the workflow wrote it."""
    for block in text.split("\n\n"):
        if block.startswith(prefix):
            return block[len(prefix) :].strip()
    return None


def _payload(answer_key: str, text_key: str, answer: str | None) -> dict[str, Any]:
    """The ideal structured reply: the reference answer, or a clarifying question without one."""
    return {
        answer_key: answer or "",
        text_key: "Reference answer from the gold set." if answer else "",
        "assumptions": [],
        "needs_clarification": not answer,
        "clarifying_question": "" if answer else _DECLINE,
    }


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
            text = _between(user, "Question: ")
            item = self._questions.get(text or "")
            if item is None:
                raise KeyError(f"oracle: no gold item for question {text!r}")
            return _payload("sql", "explanation", item.reference_sql)
        if "where_clause" in props:
            text = _between(user, "Insight: ")
            ins = self._insights.get(text or "")
            if ins is None:
                raise KeyError(f"oracle: no gold insight {text!r}")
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
