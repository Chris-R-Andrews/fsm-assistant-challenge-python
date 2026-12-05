"""Schema context: what the model is told about the database, and the guard's allowlist.

Introspected from the database itself (``sqlite_master`` + ``PRAGMA table_info``) so the
allowlist can never drift from what actually exists, then annotated with hand-written notes
(units, semantics, label caveats) that the raw DDL does not carry.

The prompt text must be **byte-stable** across requests (it is the cached prompt prefix) and
**identical between the fixture database and the real one** (recorded LLM responses are keyed
by the request). So it contains no row counts, timestamps or anything data-dependent.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

# Time split used for rule scoring (end dates exclusive). Defined here because the schema
# description tells the model about it.
DISCOVERY_WINDOW = ("2019-01-01", "2019-08-01")
HOLDOUT_WINDOW = ("2019-08-01", "2019-11-01")

TABLE_NOTES: dict[str, str] = {
    "transactions": (
        "One row per card transaction, 2019-01-01 to 2019-10-31. The table a rule filters."
    ),
    "fraud_labels": (
        "Fraud label per transaction. Only about two thirds of transactions have a row here; "
        "a transaction without a row is UNLABELLED (unknown), not legitimate. About 0.17% of "
        "labelled transactions are fraud."
    ),
    "cards": "Payment cards; each belongs to one user.",
    "users": "Card holders (customers).",
    "merchants": "Merchants; mcc links to mcc_codes.",
    "merchant_locations": "Physical locations of merchants (city/state/zip).",
    "mcc_codes": "Merchant Category Code descriptions.",
}

COLUMN_NOTES: dict[tuple[str, str], str] = {
    ("transactions", "date"): "TEXT 'YYYY-MM-DD HH:MM:SS'; use date()/strftime() to bucket",
    ("transactions", "amount_usd_cents"): (
        "integer US cents (divide by 100.0 for dollars); negative = refund/reversal"
    ),
    ("transactions", "errors"): "NULL when the transaction had no error",
    ("transactions", "card_id"): "-> cards.id",
    ("transactions", "merchant_id"): "-> merchants.id",
    ("transactions", "merchant_location_id"): "-> merchant_locations.id",
    ("fraud_labels", "transaction_id"): (
        "TEXT copy of transactions.id; join with fraud_labels.transaction_id = transactions.id"
    ),
    ("fraud_labels", "is_fraud"): "1 = fraud, 0 = not fraud",
    ("cards", "user_id"): "-> users.id",
    ("cards", "has_chip"): "0/1",
    ("cards", "card_on_dark_web"): "0/1; card details seen on the dark web (0 for every card here)",
    ("cards", "credit_limit_usd_cents"): "integer US cents",
    ("cards", "expires"): "TEXT date",
    ("cards", "acct_open_date"): "TEXT date",
    ("users", "per_capita_income_usd_cents"): "integer US cents",
    ("users", "yearly_income_usd_cents"): "integer US cents",
    ("users", "total_debt_usd_cents"): "integer US cents",
    ("users", "birth_date"): "TEXT date",
    ("merchants", "mcc"): "-> mcc_codes.mcc",
    ("merchant_locations", "merchant_id"): "-> merchants.id",
}

# Prompt order: the table a rule filters first, then the labels, then dimensions.
TABLE_ORDER = [
    "transactions",
    "fraud_labels",
    "cards",
    "users",
    "merchants",
    "merchant_locations",
    "mcc_codes",
]

_CHECK_IN = re.compile(r"CHECK\s*\(\s*(\w+)\s+IN\s*\(([^)]*)\)\s*\)", re.IGNORECASE)


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    note: str = ""
    values: tuple[str, ...] = ()  # allowed values from a CHECK (... IN (...)) constraint


@dataclass(frozen=True)
class Table:
    name: str
    note: str
    columns: tuple[Column, ...]


@dataclass(frozen=True)
class Schema:
    tables: tuple[Table, ...]
    allowlist: dict[str, frozenset[str]] = field(default_factory=dict)

    def table(self, name: str) -> Table | None:
        return next((t for t in self.tables if t.name == name.lower()), None)

    def column_types(self) -> dict[str, dict[str, str]]:
        """``{table: {column: type}}`` — the mapping sqlglot's qualifier wants."""
        return {t.name: {c.name: c.type or "TEXT" for c in t.columns} for t in self.tables}


def load_schema(conn: sqlite3.Connection) -> Schema:
    rows = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    ddl = {name.lower(): sql or "" for name, sql in rows}
    names = [n for n in TABLE_ORDER if n in ddl] + sorted(n for n in ddl if n not in TABLE_ORDER)

    tables = []
    for name in names:
        domains = {
            col.lower(): tuple(v.strip().strip("'\"") for v in vals.split(","))
            for col, vals in _CHECK_IN.findall(ddl[name])
        }
        cols = tuple(
            Column(
                name=cname.lower(),
                type=(ctype or "").upper(),
                note=COLUMN_NOTES.get((name, cname.lower()), ""),
                values=domains.get(cname.lower(), ()),
            )
            for _cid, cname, ctype, *_rest in conn.execute(f'PRAGMA table_info("{name}")')
        )
        tables.append(Table(name=name, note=TABLE_NOTES.get(name, ""), columns=cols))

    allowlist = {t.name: frozenset(c.name for c in t.columns) for t in tables}
    return Schema(tables=tuple(tables), allowlist=allowlist)


def describe_for_prompt(schema: Schema) -> str:
    """Compact, deterministic schema description for the system prompt."""
    lines = ["Tables (SQLite). Only these tables and columns exist:"]
    for t in schema.tables:
        lines.append("")
        lines.append(f"{t.name} — {t.note}" if t.note else t.name)
        for c in t.columns:
            bits = [c.type] if c.type else []
            if c.values:
                bits.append("one of " + ", ".join(f"'{v}'" for v in c.values))
            if c.note:
                bits.append(c.note)
            lines.append(f"  - {c.name}: {'; '.join(bits)}")
    lines += [
        "",
        "Data facts:",
        "  - Money columns are integer US cents. A user's '$1,000' is 100000 cents.",
        "  - Booleans are integers 0/1.",
        "  - Dates are TEXT; transactions run 2019-01-01 to 2019-10-31.",
        "  - About 1/3 of transactions have no fraud_labels row. They are UNKNOWN, not legitimate.",
        "    Fraud rates and precision use an INNER JOIN to fraud_labels (labelled rows only);",
        "    never COALESCE a missing label to 0. Say so in assumptions when it matters.",
        "  - Fraud is rare (about 0.17% of labelled transactions), so compare rates, not counts.",
        f"  - Rule scoring uses a time split: discovery {DISCOVERY_WINDOW[0]}..2019-07-31,"
        f" holdout {HOLDOUT_WINDOW[0]}..2019-10-31.",
    ]
    return "\n".join(lines)


def schema_as_dict(schema: Schema) -> dict:
    """JSON-friendly schema for the API."""
    return {
        "tables": [
            {
                "name": t.name,
                "note": t.note,
                "columns": [
                    {"name": c.name, "type": c.type, "note": c.note, "values": list(c.values)}
                    for c in t.columns
                ],
            }
            for t in schema.tables
        ],
        "windows": {
            "discovery": {"start": DISCOVERY_WINDOW[0], "end_exclusive": DISCOVERY_WINDOW[1]},
            "holdout": {"start": HOLDOUT_WINDOW[0], "end_exclusive": HOLDOUT_WINDOW[1]},
        },
    }
