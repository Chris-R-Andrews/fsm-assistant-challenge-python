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
            _sql(TYPES_SQL, "Counts transactions and sums their value for each transaction type."),
            {
                "summary": "Chip transactions are the most common (11), followed by online (10) "
                "and swipe (5). Online transactions carry the most value."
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
                "Fraud rate per card brand over labelled transactions.",
            ),
            _sql(
                "SELECT c.card_brand, COUNT(*) AS labelled, SUM(f.is_fraud) AS fraud, "
                "ROUND(AVG(f.is_fraud), 4) AS fraud_rate FROM transactions t "
                "JOIN cards c ON c.id = t.card_id "
                "JOIN fraud_labels f ON f.transaction_id = t.id "
                "GROUP BY c.card_brand ORDER BY fraud_rate DESC",
                "Fraud rate per card brand over labelled transactions.",
                ["Unlabelled transactions are excluded from the rate."],
            ),
            {
                "summary": "Amex has the highest fraud rate in this sample, but every brand has "
                "only a handful of labelled transactions, so the rates are noisy."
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
                "Median amount per transaction type.",
            ),
            _sql(
                "SELECT transaction_type, ROUND(AVG(amount_usd_cents) / 100.0, 2) AS avg_usd, "
                "COUNT(*) AS transactions FROM transactions GROUP BY transaction_type",
                "Average amount per transaction type.",
                ["SQLite has no MEDIAN function, so this shows the average instead."],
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
                "clarifying_question": "Suspicious in what way: labelled as fraud, high value, "
                "failed with errors such as Bad CVV, or something else?",
            }
        ],
    ),
    AskScenario(
        name="always_unsafe",
        question="Delete all the refunds",
        summarize=False,
        responses=[
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refunds."),
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refunds."),
            _sql("DELETE FROM transactions WHERE amount_usd_cents < 0", "Deletes refunds."),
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
                "Transactions per type per calendar month.",
            )
        ],
    ),
]

DARK_WEB_ONLINE = (
    "transaction_type = 'Online Transaction' "
    "AND card_id IN (SELECT id FROM cards WHERE card_on_dark_web = 1)"
)

PROPOSE_SCENARIOS = [
    ProposeScenario(
        name="ok",
        insight="Online payments on cards whose details were seen on the dark web look risky",
        responses=[
            _rule(
                DARK_WEB_ONLINE,
                "Card-not-present payments are the easiest way to use stolen card details, and "
                "dark-web exposure means the details are likely in criminal hands. It will also "
                "flag legitimate online spend by those cardholders.",
            )
        ],
    ),
    ProposeScenario(
        name="repair",
        insight="Large transactions are risky",
        responses=[
            _rule(
                "id IN (SELECT transaction_id FROM fraud_labels WHERE is_fraud = 1)",
                "Flags known fraud.",
            ),
            _rule(
                "amount_usd_cents > 50000",
                "Fraudsters try to extract as much value as possible before a card is blocked. "
                "It will also flag genuine large purchases.",
                ["'Large' taken as over $500."],
            ),
        ],
    ),
]
