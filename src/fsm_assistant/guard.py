"""SQL guard: decide whether a piece of SQL may run, before it reaches SQLite.

Checks, in order (the first failure is the rejection reason):

1. It parses (sqlglot, SQLite dialect) to **exactly one** statement.
2. The statement is a read: a ``SELECT`` (``WITH … SELECT`` and ``UNION``/``INTERSECT``/
   ``EXCEPT`` of selects are fine). Nothing anywhere in the tree may write, alter, attach,
   pragma, vacuum, or run a transaction command.
3. No denied functions (``load_extension`` and file-access helpers).
4. Every table is in the schema allowlist (or a CTE defined in the same query); table-valued
   functions such as ``pragma_table_info()`` are refused.
5. Every column resolves against the schema (sqlglot's qualifier, with validation).
6. A ``LIMIT`` is added to the outermost query if it has none.

This is a layer, not the only one: the executor also opens the database read-only with
``PRAGMA query_only`` and a time cap (see ``db.py``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError, ParseError
from sqlglot.optimizer.qualify import qualify

from .schema import Schema

# sqlglot logs a warning when it falls back to a generic Command; the guard reports it instead.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

DIALECT = "sqlite"

DENIED_FUNCTIONS = frozenset(
    {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "zipfile", "sqlar"}
)


def _node_types(*names: str) -> tuple[type, ...]:
    """Expression classes by name, skipping any this sqlglot version does not define."""
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


WRITE_NODES = _node_types(
    "Insert",
    "Update",
    "Delete",
    "Merge",
    "Create",
    "Drop",
    "Alter",
    "AlterTable",
    "TruncateTable",
    "Pragma",
    "Attach",
    "Detach",
    "Command",
    "Transaction",
    "Commit",
    "Rollback",
    "Use",
    "Set",
    "Into",
    "LoadData",
    "Analyze",
)

READ_ROOTS = _node_types("Select", "Union", "Intersect", "Except")


class GuardError(Exception):
    """SQL refused by the guard. ``reason`` is written for both the user and the model."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class GuardResult:
    sql: str  # the SQL to execute (with LIMIT added if it had none)
    tables: list[str] = field(default_factory=list)
    limit_added: bool = False


def _parse_one(sql: str) -> exp.Expression:
    text = sql.strip()
    if not text:
        raise GuardError("Empty SQL.")
    try:
        statements = [s for s in sqlglot.parse(text, read=DIALECT) if s is not None]
    except ParseError as e:
        first = e.errors[0]["description"] if e.errors else str(e)
        raise GuardError(f"SQL does not parse: {first}") from e
    if len(statements) != 1:
        raise GuardError(f"Exactly one statement is allowed; got {len(statements)}.")
    return statements[0]


def _check_read_only(tree: exp.Expression) -> None:
    if not isinstance(tree, READ_ROOTS):
        kind = tree.key.upper() if isinstance(tree, exp.Expression) else type(tree).__name__
        raise GuardError(f"Only SELECT queries are allowed; got {kind}.")
    for node in tree.walk():
        if isinstance(node, WRITE_NODES):
            raise GuardError(f"{node.key.upper()} is not allowed; queries must be read-only.")


def _check_functions(tree: exp.Expression) -> None:
    for fn in tree.find_all(exp.Func):
        name = (fn.name if isinstance(fn, exp.Anonymous) else fn.sql_name()).lower()
        if name in DENIED_FUNCTIONS:
            raise GuardError(f"Function {name}() is not allowed.")


def _check_tables(tree: exp.Expression, schema: Schema) -> list[str]:
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    used: list[str] = []
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise GuardError(
                "Table-valued functions are not allowed in FROM. Query schema tables only."
            )
        if table.args.get("db") or table.args.get("catalog"):
            raise GuardError("Schema-qualified table names (e.g. main.x) are not allowed.")
        name = table.name.lower()
        if name in cte_names:
            continue
        if name not in schema.allowlist:
            known = ", ".join(sorted(schema.allowlist))
            raise GuardError(f"Unknown table '{table.name}'. Known tables: {known}.")
        if name not in used:
            used.append(name)
    return used


def _check_columns(tree: exp.Expression, schema: Schema) -> None:
    try:
        qualify(
            tree.copy(),
            schema=schema.column_types(),
            dialect=DIALECT,
            validate_qualify_columns=True,
            quote_identifiers=False,
        )
    except OptimizeError as e:
        msg = str(e).split(". Line:")[0].rstrip(".")
        if "could not be resolved" in msg:
            msg += " (unknown, or ambiguous across joined tables; qualify it with a table alias)"
        raise GuardError(f"{msg}.") from e
    except Exception as e:  # sqlglot raises a few other types on odd input
        raise GuardError(f"Columns could not be resolved: {e}") from e


def check_sql(sql: str, schema: Schema, *, max_rows: int = 1000) -> GuardResult:
    """Validate ``sql``; return the SQL to run, or raise ``GuardError`` with the reason."""
    tree = _parse_one(sql)
    _check_read_only(tree)
    _check_functions(tree)
    tables = _check_tables(tree, schema)
    _check_columns(tree, schema)

    if tree.args.get("limit") is None:
        final_sql = tree.limit(max_rows, copy=True).sql(dialect=DIALECT)
        return GuardResult(sql=final_sql, tables=tables, limit_added=True)
    return GuardResult(sql=sql.strip().rstrip(";").strip(), tables=tables, limit_added=False)
