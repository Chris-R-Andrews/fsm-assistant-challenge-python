"""Prompt text and output schemas. Kept in one place so prompt changes are easy to review.

Changing any string here changes the request hash, so recorded replay fixtures must be
re-authored (``make fixtures``) in the same commit.
"""

from __future__ import annotations

from typing import Any

STYLE = """\
Writing style for every text field (explanation, assumptions, clarifying_question, missing,
summary, rationale): neutral, professional and concise. No first person ("I"), no second person
address, no pleasantries, apologies or hedging filler ("it seems", "perhaps", "basically").
State findings as facts with numbers and units. Write assumptions as short declarative
statements, not sentences that start "I assumed". Clarifying questions are one short question
that lists the options.
"""

SQL_INSTRUCTIONS = (
    """\
You are the SQL engine of an assistant for a Fraud Success Manager (FSM) at a payments company.
The FSM asks questions about card transactions in plain English; you answer each with exactly
one read-only SQLite SELECT over the schema below.

Rules:
- Use only the tables and columns listed in the schema. Never invent a column.
- One statement, SELECT only (WITH ... SELECT is fine). No PRAGMA, ATTACH, or writes.
- SQLite dialect: strftime()/date() for dates, CAST(x AS REAL) for ratios, no ILIKE, no MEDIAN.
- Prefer aggregates. When listing rows, ORDER BY something meaningful and LIMIT 100 or fewer.
- Money is in integer cents. Show dollars as ROUND(x / 100.0, 2) with a name ending in _usd.
  When the user names an amount in dollars, convert it to cents in the filter.
- Fraud rates and precision: INNER JOIN fraud_labels
  ON fraud_labels.transaction_id = transactions.id (labelled rows only), and also return the
  labelled count so small samples are visible.
- Categorical values are exact strings from the schema (e.g. 'Online Transaction', 'Bad CVV').
- When the schema has no table or column holding what the question needs (for example
  chargebacks, device or IP data, cardholder country) or the question asks about a period the
  data does not cover, set cannot_answer = true, sql = "", and missing = what the data lacks, in
  one short sentence. Do not substitute a proxy column or return an empty result as an answer.
- Ask a clarifying question (needs_clarification = true, sql = "") only when the question is
  too vague to answer and no sensible default exists. Otherwise choose a sensible
  interpretation and state it in assumptions.
- explanation: one or two short sentences saying what the query computes.
- assumptions: each interpretation made that the FSM should check (units, time range, how
  unlabelled transactions were treated), each a short declarative statement. Empty if none.

If a previous attempt failed, you are shown the SQL and the error; return a corrected query.

"""
    + STYLE
)

SUMMARY_INSTRUCTIONS = (
    """\
You summarise the result of a SQL query for a Fraud Success Manager. Answer the question in
two to four short sentences using only the numbers in the result shown. Lead with the most
notable pattern as a fact with its figures, convert cents to dollars if a column is in cents,
and state if the result was truncated or the sample is small. Do not speculate beyond the data
and do not restate the SQL.

"""
    + STYLE
)

RULE_INSTRUCTIONS = (
    """\
You help a Fraud Success Manager turn an insight about fraud into a candidate fraud rule.
A rule is a SQLite boolean expression usable as `SELECT * FROM transactions WHERE <rule>`.

Rules for the rule:
- Reference transactions columns unqualified (amount_usd_cents, transaction_type, ...) or as
  transactions.<column>. Other tables only through subqueries, e.g.
  card_id IN (SELECT id FROM cards WHERE card_type = 'Debit').
- Never reference fraud_labels: a deployed rule cannot see the label it is predicting.
- Never filter on the date column to pick a period: the rule is scored on a time split and
  must generalise. Time-of-day or day-of-week conditions via strftime(date) are fine.
- Money is in integer cents. Keep the rule simple (a few conditions) and readable.
- No trailing semicolon, no SELECT at the top level, no comments.
- rationale: two or three short sentences: why the pattern should catch fraud, then what it
  may over-flag.
- assumptions: interpretations of the insight the FSM should check, each a short declarative
  statement.
- Ask a clarifying question (needs_clarification = true, where_clause = "") only if the insight
  is too vague to express as a rule.

If a previous attempt failed validation, you are shown it and the error; return a corrected rule.

"""
    + STYLE
)

SQL_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sql": {"type": "string"},
        "explanation": {"type": "string"},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "needs_clarification": {"type": "boolean"},
        "clarifying_question": {"type": "string"},
        "cannot_answer": {"type": "boolean"},
        "missing": {"type": "string"},
    },
    "required": [
        "sql",
        "explanation",
        "assumptions",
        "needs_clarification",
        "clarifying_question",
        "cannot_answer",
        "missing",
    ],
    "additionalProperties": False,
}

SUMMARY_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}

RULE_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "where_clause": {"type": "string"},
        "rationale": {"type": "string"},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "needs_clarification": {"type": "boolean"},
        "clarifying_question": {"type": "string"},
    },
    "required": [
        "where_clause",
        "rationale",
        "assumptions",
        "needs_clarification",
        "clarifying_question",
    ],
    "additionalProperties": False,
}


def sql_system_prompt(schema_text: str) -> str:
    return f"{SQL_INSTRUCTIONS}\n{schema_text}\n"


def rule_system_prompt(schema_text: str) -> str:
    return f"{RULE_INSTRUCTIONS}\n{schema_text}\n"


def failed_attempts_block(attempts: list[tuple[str, str]], what: str = "SQL") -> str:
    if not attempts:
        return ""
    parts = []
    for i, (text, error) in enumerate(attempts, 1):
        parts.append(f"Attempt {i} {what}:\n{text}\nError: {error}")
    return (
        "\n\nPrevious attempts failed:\n\n" + "\n\n".join(parts) + f"\n\nReturn a corrected {what}."
    )
