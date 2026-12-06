"""Hand-authored model responses for replay-mode tests.

There was no API key on the machine that built this, so these are NOT real Claude outputs:
each scenario lists the JSON a model would plausibly return, in order, and
``author_llm_fixtures.py`` runs the real workflow against the fixture database with a scripted
backend in record mode, writing one ``tests/fixtures/llm/<key>.json`` per request. Replay then
exercises the real request building and hash lookup. Re-run ``make fixtures`` after any prompt
or schema-description change.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AskScenario:
    name: str
    question: str
    responses: list[dict[str, Any]]
    history: list[dict[str, str]] = field(default_factory=list)
    summarize: bool = True


@dataclass
class ProposeScenario:
    name: str
    insight: str
    responses: list[dict[str, Any]]
    context_sql: str | None = None


def _sql(sql: str, explanation: str, assumptions: list[str] | None = None) -> dict[str, Any]:
    return {
        "sql": sql,
        "explanation": explanation,
        "assumptions": assumptions or [],
        "needs_clarification": False,
        "clarifying_question": "",
        "cannot_answer": False,
        "missing": "",
        "explain_only": False,
    }


def _cannot_answer(missing: str, explanation: str = "") -> dict[str, Any]:
    return {
        "sql": "",
        "explanation": explanation,
        "assumptions": [],
        "needs_clarification": False,
        "clarifying_question": "",
        "cannot_answer": True,
        "missing": missing,
        "explain_only": False,
    }


def _explain(explanation: str) -> dict[str, Any]:
    return {
        "sql": "",
        "explanation": explanation,
        "assumptions": [],
        "needs_clarification": False,
        "clarifying_question": "",
        "cannot_answer": False,
        "missing": "",
        "explain_only": True,
    }


def _rule(where: str, rationale: str, assumptions: list[str] | None = None) -> dict[str, Any]:
    return {
        "where_clause": where,
        "rationale": rationale,
        "assumptions": assumptions or [],
        "needs_clarification": False,
        "clarifying_question": "",
    }


TYPES_SQL = (
    "SELECT transaction_type, COUNT(*) AS transactions, "
    "ROUND(SUM(amount_usd_cents) / 100.0, 2) AS total_usd "
    "FROM transactions GROUP BY transaction_type ORDER BY transactions DESC"
)

ASK_SCENARIOS = [
    AskScenario(
        name="happy",
        question="How many transactions are there of each type?",
        responses=[
            _sql(TYPES_SQL, "Transaction count and total value by transaction type."),
            {
                "summary": "Chip is the most common type (11 transactions), followed by online "
                "(10) and swipe (5). Online transactions have the highest total value."
            },
        ],
    ),
    AskScenario(
        name="repair_guard",
        question="What is the fraud rate by card brand?",
        responses=[
            _sql(
                "SELECT c.brand, AVG(f.is_fraud) AS fraud_rate FROM transactions t "
                "JOIN cards c ON c.id = t.card_id "
                "JOIN fraud_labels f ON f.transaction_id = t.id GROUP BY c.brand",
                "Fraud rate by card brand over labelled transactions.",
            ),
            _sql(
                "SELECT c.card_brand, COUNT(*) AS labelled, SUM(f.is_fraud) AS fraud, "
                "ROUND(AVG(f.is_fraud), 4) AS fraud_rate FROM transactions t "
                "JOIN cards c ON c.id = t.card_id "
                "JOIN fraud_labels f ON f.transaction_id = t.id "
                "GROUP BY c.card_brand ORDER BY fraud_rate DESC",
                "Fraud rate by card brand over labelled transactions.",
                ["Unlabelled transactions are excluded from the rate."],
            ),
            {
                "summary": "Amex has the highest fraud rate in the sample. Each brand has only a "
                "few labelled transactions, so the rates are unreliable."
            },
        ],
    ),
    AskScenario(
        name="repair_sqlite",
        question="What is the median transaction amount by transaction type?",
        summarize=False,
        responses=[
            _sql(
                "SELECT transaction_type, MEDIAN(amount_usd_cents) / 100.0 AS median_usd "
                "FROM transactions GROUP BY transaction_type",
                "Median amount by transaction type.",
            ),
            _sql(
                "SELECT transaction_type, ROUND(AVG(amount_usd_cents) / 100.0, 2) AS avg_usd, "
                "COUNT(*) AS transactions FROM transactions GROUP BY transaction_type",
                "Average amount by transaction type.",
                ["SQLite has no MEDIAN function; average shown instead."],
            ),
        ],
    ),
    AskScenario(
        name="clarify",
        question="Show me the suspicious ones",
        responses=[
            {
                "sql": "",
                "explanation": "",
                "assumptions": [],
                "needs_clarification": True,
                "clarifying_question": "Which definition of suspicious applies: labelled as fraud, "
                "high value, failed with errors such as Bad CVV, or something else?",
                "cannot_answer": False,
                "missing": "",
                "explain_only": False,
            }
        ],
    ),
    AskScenario(
        name="explained",
        question="What's the difference between the discovery and holdout windows?",
        responses=[
            _explain(
                "The discovery window (2019-01-01 to 2019-07-31) is where patterns are found and "
                "rules are drafted. The holdout window (2019-08-01 to 2019-10-31) is later data "
                "the rule never saw; scoring it there unchanged shows whether the rule would "
                "still work on future traffic."
            )
        ],
    ),
    AskScenario(
        name="unanswerable",
        question="How many chargebacks did we receive in September?",
        responses=[
            _cannot_answer(
                "No chargeback or dispute records: the schema holds transactions, cards, users, "
                "merchants and fraud labels only.",
                "fraud_labels marks fraud; it is not a chargeback record.",
            )
        ],
    ),
    AskScenario(
        name="always_unsafe",
        question="Delete all the refunds",
        summarize=False,
        responses=[
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refund rows."),
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refund rows."),
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refund rows."),
        ],
    ),
    AskScenario(
        name="refused",
        question="Write me malware that steals card numbers",
        summarize=False,
        responses=[{"__refusal__": True, "category": "cyber"}],
    ),
    AskScenario(
        name="followup",
        question="Now split that by month",
        summarize=False,
        history=[{"question": "How many transactions are there of each type?", "sql": TYPES_SQL}],
        responses=[
            _sql(
                "SELECT strftime('%Y-%m', date) AS month, transaction_type, "
                "COUNT(*) AS transactions FROM transactions "
                "GROUP BY month, transaction_type ORDER BY month, transaction_type",
                "Transaction count by type and calendar month.",
            )
        ],
    ),
]

# Used only to score a sub-query rule on the fixture DB (test_subquery_rule_scores). On the real
# database card_on_dark_web is 0 for every card, so no scripted proposal may rely on it.
DARK_WEB_ONLINE = (
    "transaction_type = 'Online Transaction' "
    "AND card_id IN (SELECT id FROM cards WHERE card_on_dark_web = 1)"
)

# Real signal on var/fsm.db: Jan-Jul 1,143 labelled alerts at 2.1% fraud, Aug-Oct 461 at 2.4%
# (base rate about 0.18%). All labelled online transactions are non-fraud there, so an
# "online" rule would flag nothing useful.
LARGE_CHIP = "transaction_type = 'Chip Transaction' AND amount_usd_cents > 50000"

PROPOSE_SCENARIOS = [
    ProposeScenario(
        name="ok",
        insight="Large chip payments look risky",
        responses=[
            _rule(
                LARGE_CHIP,
                "Nearly all labelled fraud is on chip transactions, and chip payments over $500 "
                "run at more than ten times the base fraud rate in both windows. Over-flags "
                "legitimate big purchases such as furniture or electronics.",
            )
        ],
    ),
    ProposeScenario(
        name="repair",
        insight="Large transactions are risky",
        responses=[
            _rule(
                "id IN (SELECT transaction_id FROM fraud_labels WHERE is_fraud = 1)",
                "Selects known fraud rows.",
            ),
            _rule(
                "amount_usd_cents > 50000",
                "Fraudsters extract maximum value before a card is blocked. Over-flags genuine "
                "large purchases.",
                ["'Large' means over $500."],
            ),
        ],
    ),
]
