"""Hand-authored model responses for the keyless demo (``FSM_LLM_MODE=replay`` on ``var/fsm.db``).

Separate from ``llm_scenarios.py`` (the test scenarios, authored on the small fixture DB): these
are authored against the real working database, so the SQL runs on the real rows and the summary
requests (which carry the result rows) match what the app sends. ``author_llm_fixtures.py``
writes them to ``tests/fixtures/llm_demo/``; the API's replay mode reads that directory after
``tests/fixtures/llm/``. The test suite never reads it.

What a reviewer can click, each answered without an error:

* every starter in ``frontend/src/components/Composer.tsx`` (``STARTERS``);
* after each starter, both follow-up chips (``Does it hold in Aug–Oct?``, ``Break down by
  month``), and then the other chip (history of two);
* "Create rule from finding" on each starter answer (``/api/rules/propose`` with the summary as
  the insight and the answer's SQL as context).

Every SQL was run on ``var/fsm.db`` by hand, and every summary uses only numbers the query returns.
NOT real Claude outputs (no API key when written, TODO T-25).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tests.fixtures.llm_scenarios import ASK_SCENARIOS, _rule, _sql


@dataclass
class DemoAsk:
    question: str
    responses: list[dict[str, Any]]  # SQL attempt(s), then the summary


@dataclass
class DemoStarter:
    question: str
    responses: list[dict[str, Any]]  # SQL attempt(s), then the summary
    follow_ups: list[DemoAsk]
    rule: dict[str, Any]  # the reply to "Create rule from finding"


# The chips under an answer (Composer.tsx): the holdout label comes from GET /api/schema.
HOLDS = "Does it hold in Aug–Oct?"
BY_MONTH = "Break down by month"

LABELLED = "Fraud rate is fraud over labelled transactions; unlabelled transactions are excluded."
WINDOWS = "Jan–Jul is 2019-01-01 to 2019-07-31; Aug–Oct is 2019-08-01 to 2019-10-31."


def _summary(text: str) -> dict[str, Any]:
    return {"summary": text}


def _sql_replies(name: str) -> list[dict[str, Any]]:
    """The SQL replies of a test scenario, so a shared request key gets the same response."""
    sc = next(s for s in ASK_SCENARIOS if s.name == name)
    return [r for r in sc.responses if "sql" in r]


# ---------------------------------------------------------------- starter 1: transaction types

TYPES_BY_WINDOW_SQL = (
    "SELECT transaction_type, SUM(date >= '2019-08-01') AS aug_oct_transactions, "
    "SUM(date < '2019-08-01') AS jan_jul_transactions, "
    "ROUND(SUM(CASE WHEN date >= '2019-08-01' THEN amount_usd_cents ELSE 0 END) / 100.0, 2) "
    "AS aug_oct_total_usd "
    "FROM transactions GROUP BY transaction_type ORDER BY aug_oct_transactions DESC"
)
TYPES_BY_MONTH_SQL = (
    "SELECT strftime('%Y-%m', date) AS month, COUNT(*) AS transactions, "
    "SUM(transaction_type = 'Chip Transaction') AS chip_transactions, "
    "SUM(transaction_type = 'Swipe Transaction') AS swipe_transactions, "
    "SUM(transaction_type = 'Online Transaction') AS online_transactions "
    "FROM transactions GROUP BY month ORDER BY month"
)

TYPES = DemoStarter(
    question="How many transactions are there of each type?",
    responses=[
        *_sql_replies("happy"),
        _summary(
            "Chip is the most common type: 823,180 transactions worth $33,592,411.57. Swipe "
            "follows with 196,799 ($7,940,945.72) and online with 139,987 ($7,941,698.02), so "
            "online carries slightly more value than swipe from fewer transactions."
        ),
    ],
    follow_ups=[
        DemoAsk(
            HOLDS,
            [
                _sql(
                    TYPES_BY_WINDOW_SQL,
                    "Transaction count by type in each window, and the Aug–Oct value.",
                    [WINDOWS],
                ),
                _summary(
                    "The mix holds in Aug–Oct 2019: chip leads with 249,098 transactions, then "
                    "swipe with 59,786 and online with 42,166, the same order as Jan–Jul "
                    "(574,082, 137,013 and 97,821). Online again carries close to swipe's value: "
                    "$2,368,724.07 against $2,395,949.17."
                ),
            ],
        ),
        DemoAsk(
            BY_MONTH,
            [
                _sql(
                    TYPES_BY_MONTH_SQL,
                    "Transaction count per calendar month, in total and by type.",
                    ["Months are calendar months of the transaction date."],
                ),
                _summary(
                    "Monthly volume is steady, from 106,385 transactions in February to 118,906 "
                    "in July. Chip, swipe and online keep the same order every month, with chip "
                    "at 75,523 to 84,429 a month."
                ),
            ],
        ),
    ],
    rule=_rule(
        "transaction_type = 'Online Transaction'",
        "Card-not-present payments are the usual route for using stolen card details, and "
        "online transactions carry nearly the same total value as swipe from fewer "
        "transactions. Over-flags all legitimate online spend.",
        ["The finding describes volume, not fraud; the rule tests whether online volume is risky."],
    ),
)

# ---------------------------------------------------------------- starter 2: fraud rate by brand

BRAND_BY_WINDOW_SQL = (
    "SELECT c.card_brand, SUM(t.date >= '2019-08-01') AS aug_oct_labelled, "
    "SUM(CASE WHEN t.date >= '2019-08-01' THEN f.is_fraud ELSE 0 END) AS aug_oct_fraud, "
    "ROUND(AVG(CASE WHEN t.date >= '2019-08-01' THEN f.is_fraud END), 4) AS aug_oct_fraud_rate, "
    "SUM(t.date < '2019-08-01') AS jan_jul_labelled, "
    "SUM(CASE WHEN t.date < '2019-08-01' THEN f.is_fraud ELSE 0 END) AS jan_jul_fraud, "
    "ROUND(AVG(CASE WHEN t.date < '2019-08-01' THEN f.is_fraud END), 4) AS jan_jul_fraud_rate "
    "FROM transactions t JOIN cards c ON c.id = t.card_id "
    "JOIN fraud_labels f ON f.transaction_id = t.id "
    "GROUP BY c.card_brand ORDER BY aug_oct_fraud_rate DESC"
)
BRAND_BY_MONTH_SQL = (
    "SELECT strftime('%Y-%m', t.date) AS month, COUNT(*) AS labelled, SUM(f.is_fraud) AS fraud, "
    "ROUND(AVG(f.is_fraud), 4) AS fraud_rate, "
    "SUM(CASE WHEN c.card_brand = 'Discover' THEN f.is_fraud ELSE 0 END) AS discover_fraud, "
    "ROUND(AVG(CASE WHEN c.card_brand = 'Discover' THEN f.is_fraud END), 4) "
    "AS discover_fraud_rate, "
    "ROUND(AVG(CASE WHEN c.card_brand = 'Visa' THEN f.is_fraud END), 4) AS visa_fraud_rate, "
    "ROUND(AVG(CASE WHEN c.card_brand = 'Mastercard' THEN f.is_fraud END), 4) "
    "AS mastercard_fraud_rate, "
    "ROUND(AVG(CASE WHEN c.card_brand = 'Amex' THEN f.is_fraud END), 4) AS amex_fraud_rate "
    "FROM transactions t JOIN cards c ON c.id = t.card_id "
    "JOIN fraud_labels f ON f.transaction_id = t.id GROUP BY month ORDER BY month"
)

BRANDS = DemoStarter(
    question="What is the fraud rate by card brand?",
    responses=[
        *_sql_replies("repair_guard"),  # a guard rejection, then the repaired query
        _summary(
            "Discover has the highest fraud rate: 0.33% (66 fraud of 20,048 labelled "
            "transactions). Visa follows at 0.19% (557 of 289,551); Mastercard and Amex are both "
            "at 0.16% (660 of 419,004 and 77 of 48,736)."
        ),
    ],
    follow_ups=[
        DemoAsk(
            HOLDS,
            [
                _sql(
                    BRAND_BY_WINDOW_SQL,
                    "Fraud rate by card brand in each window, over labelled transactions.",
                    [WINDOWS, LABELLED],
                ),
                _summary(
                    "Discover stays highest in Aug–Oct 2019 at 0.28% (17 fraud of 5,997 "
                    "labelled), against 0.35% in Jan–Jul. Visa rises to 0.22% (194 of 87,862) and "
                    "Mastercard to 0.17% (218 of 126,333), while Amex falls to 0.02% (3 of "
                    "14,677). Discover's holdout sample is small: 17 fraud cases."
                ),
            ],
        ),
        DemoAsk(
            BY_MONTH,
            [
                _sql(
                    BRAND_BY_MONTH_SQL,
                    "Monthly fraud rate over labelled transactions, overall and by card brand.",
                    [LABELLED],
                ),
                _summary(
                    "The overall monthly fraud rate ranges from 0.12% (September) to 0.23% "
                    "(October). Discover has the highest brand rate in 7 of the 8 months to "
                    "August, peaking at 0.82% in August with 17 fraud cases, then has no fraud in "
                    "September or October. Monthly Discover counts are small (0 to 17 cases)."
                ),
            ],
        ),
    ],
    rule=_rule(
        "card_id IN (SELECT id FROM cards WHERE card_brand = 'Discover')",
        "Discover cards show the highest labelled fraud rate of the four brands. The brand alone "
        "is a weak signal: it over-flags every legitimate Discover payment.",
        ["The rule flags every transaction on a Discover card."],
    ),
)

# ---------------------------------------------------------------- starter 3: merchant categories

MCC_SQL = (
    "SELECT m.mcc, c.description, COUNT(*) AS labelled_txns, SUM(f.is_fraud) AS fraud_txns, "
    "ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 2) AS fraud_rate_pct "
    "FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id "
    "JOIN merchants m ON m.id = t.merchant_id JOIN mcc_codes c ON c.mcc = m.mcc "
    "WHERE t.date >= '2019-01-01' AND t.date < '2019-08-01' "
    "GROUP BY m.mcc, c.description HAVING SUM(f.is_fraud) >= 10 "
    "ORDER BY fraud_rate_pct DESC LIMIT 10"
)
# The Jan–Jul top categories (same filter and order as MCC_SQL), reused by both follow-ups.
_TOP_MCC = (
    "SELECT m.mcc, COUNT(*) AS labelled, SUM(f.is_fraud) AS fraud "
    "FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id "
    "JOIN merchants m ON m.id = t.merchant_id "
    "WHERE t.date >= '2019-01-01' AND t.date < '2019-08-01' "
    "GROUP BY m.mcc HAVING SUM(f.is_fraud) >= 10 "
    "ORDER BY 1.0 * SUM(f.is_fraud) / COUNT(*) DESC"
)
MCC_HOLDOUT_SQL = (
    f"WITH discovery AS ({_TOP_MCC} LIMIT 10), "
    "holdout AS (SELECT m.mcc, COUNT(*) AS labelled, SUM(f.is_fraud) AS fraud "
    "FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id "
    "JOIN merchants m ON m.id = t.merchant_id "
    "WHERE t.date >= '2019-08-01' AND t.date < '2019-11-01' "
    "AND m.mcc IN (SELECT mcc FROM discovery) GROUP BY m.mcc) "
    "SELECT d.mcc, c.description, h.labelled AS aug_oct_labelled_txns, "
    "h.fraud AS aug_oct_fraud_txns, "
    "ROUND(100.0 * h.fraud / h.labelled, 2) AS aug_oct_fraud_rate_pct, "
    "ROUND(100.0 * d.fraud / d.labelled, 2) AS jan_jul_fraud_rate_pct "
    "FROM discovery d JOIN mcc_codes c ON c.mcc = d.mcc LEFT JOIN holdout h ON h.mcc = d.mcc "
    "ORDER BY jan_jul_fraud_rate_pct DESC"
)
MCC_BY_MONTH_SQL = (
    f"WITH top3 AS ({_TOP_MCC} LIMIT 3) "
    "SELECT strftime('%Y-%m', t.date) AS month, COUNT(*) AS labelled_txns, "
    "SUM(f.is_fraud) AS fraud_txns, ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 2) AS fraud_rate_pct "
    "FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id "
    "JOIN merchants m ON m.id = t.merchant_id "
    "WHERE m.mcc IN (SELECT mcc FROM top3) GROUP BY month ORDER BY month"
)

MCC = DemoStarter(
    question="Which merchant categories had the highest fraud rate in Jan–Jul 2019?",
    responses=[
        _sql(
            MCC_SQL,
            "Fraud rate per merchant category over labelled transactions, Jan–Jul 2019.",
            [
                "The window is 2019-01-01 to 2019-07-31.",
                LABELLED,
                "Categories need at least 10 fraud cases.",
            ],
        ),
        _summary(
            "Three categories stand far above the rest: computers and peripherals at 20.00% fraud "
            "(26 of 130 labelled transactions), furniture stores at 13.86% (23 of 166) and "
            "precious stones and metals at 11.69% (27 of 231). The next, antique shops, is at "
            "4.78% (13 of 272); every sample is small."
        ),
    ],
    follow_ups=[
        DemoAsk(
            HOLDS,
            [
                _sql(
                    MCC_HOLDOUT_SQL,
                    "Aug–Oct fraud rate for the ten highest-rate Jan–Jul merchant categories.",
                    [WINDOWS, LABELLED],
                ),
                _summary(
                    "The top three Jan–Jul categories stay high in Aug–Oct 2019: computers and "
                    "peripherals at 27.45% (14 fraud of 51 labelled), precious stones and metals "
                    "at 19.05% (16 of 84) and furniture stores at 11.11% (7 of 63). Gardening "
                    "supplies rises from 2.05% to 6.05% (17 of 281). Holdout samples are small: "
                    "51 to 300 labelled transactions per category."
                ),
            ],
        ),
        DemoAsk(
            BY_MONTH,
            [
                _sql(
                    MCC_BY_MONTH_SQL,
                    "Monthly fraud rate across the three highest-rate Jan–Jul merchant categories.",
                    ["The three categories are the top three by Jan–Jul fraud rate.", LABELLED],
                ),
                _summary(
                    "Across the three highest-rate Jan–Jul categories, the monthly fraud rate "
                    "ranges from 7.89% (January, 6 of 76) to 20.97% (August, 13 of 62), and stays "
                    "at 15.00% or above in each Aug–Oct month. Each month has only 58 to 88 "
                    "labelled transactions."
                ),
            ],
        ),
    ],
    rule=_rule(
        "merchant_id IN (SELECT id FROM merchants WHERE mcc IN (5045, 5712, 5094))",
        "Computer equipment, furniture and precious metals are high-value, easily resold goods, "
        "the usual targets for stolen cards. Over-flags genuine purchases at those merchants.",
        ["The three categories are MCC 5045, 5712 and 5094, the top three in Jan–Jul."],
    ),
)

DEMO_STARTERS = [TYPES, BRANDS, MCC]
