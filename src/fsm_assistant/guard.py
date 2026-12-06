"""SQL guard: decide whether a piece of SQL may run, before it reaches SQLite.

Checks, in order (the first failure is the rejection reason):

1. It parses (sqlglot, SQLite dialect) to **exactly one** statement.
2. The statement is a read: a ``SELECT`` (``WITH … SELECT`` and ``UNION``/``INTERSECT``/
   ``EXCEPT`` of selects are fine). Nothing anywhere in the tree may write, alter, attach,
   pragma, vacuum, or run a transaction command.
3. No denied functions (``load_extension`` and file-access helpers).
4. Every table is in the schema allowlist, or names a CTE visible from where it is used (its own
   query or an enclosing one); ``sqlite_*`` names and table-valued functions such as
   ``pragma_table_info()`` are refused.
5. Every column resolves against the schema (sqlglot's qualifier, with validation).
6. A ``LIMIT`` is added to the outermost query if it has none. The SQL returned is always the
   validated tree re-rendered, never the caller's text.

This is a layer, not the only one: the executor also opens the database read-only with
``PRAGMA query_only`` and a time cap (see ``db.py``).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError, ParseError, SqlglotError
from sqlglot.optimizer.qualify import qualify

from .schema import Schema

# sqlglot logs a warning when it falls back to a generic Command; the guard reports it instead.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

DIALECT = "sqlite"

DENIED_FUNCTIONS = frozenset(
    {
        "load_extension",
        "readfile",
        "writefile",
        "edit",
        "fts3_tokenizer",
        "zipfile",
        "sqlar",
        # Blob builders: SELECT zeroblob(1e9) is one row but gigabytes once hex-encoded for JSON.
        "zeroblob",
        "randomblob",
    }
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
    sql: str  # the SQL shown and stored (with LIMIT max_rows added if it had none)
    # The SQL to execute: ``sql``, except that an added LIMIT asks for one row more, so the
    # executor can tell "exactly max_rows" from "cut off at max_rows" (``QueryResult.truncated``).
    run_sql: str
    tree: exp.Expression  # the validated parse, before any LIMIT was added
    tables: list[str] = field(default_factory=list)
    limit_added: bool = False


def _parse_one(sql: str) -> exp.Expression:
    text = sql.strip()
    if not text:
        raise GuardError("Empty SQL.")
    try:
        statements = [s for s in sqlglot.parse(text, read=DIALECT) if s is not None]
    except SqlglotError as e:  # ParseError, and TokenError for e.g. an unterminated string
        errors = e.errors if isinstance(e, ParseError) else None
        first = errors[0]["description"] if errors else str(e)
        raise GuardError(f"SQL does not parse: {first}") from e
    except RecursionError as e:  # sqlglot recurses per nesting level: ~100 parentheses is enough
        raise GuardError("SQL is nested too deeply to check.") from e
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


def arg(node: exp.Expression, name: str) -> Any:
    """``node.args[name]``, tolerating sqlglot's ``from`` → ``from_`` style key renames."""
    return node.args.get(f"{name}_") or node.args.get(name)


def _visible_ctes(node: exp.Expression) -> set[str]:
    """CTE names visible at ``node``: those of every WITH on the node's enclosing queries.

    A CTE defined inside a subquery is not visible outside it, so a name is exempt from the
    allowlist only where SQLite would resolve it to the CTE rather than to a real table.
    """
    names: set[str] = set()
    while (node := node.parent) is not None:
        with_ = arg(node, "with")
        if isinstance(with_, exp.With):
            names.update(cte.alias_or_name.lower() for cte in with_.expressions)
    return names


def _check_tables(tree: exp.Expression, schema: Schema) -> list[str]:
    used: list[str] = []
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise GuardError(
                "Table-valued functions are not allowed in FROM. Query schema tables only."
            )
        if table.args.get("db") or table.args.get("catalog"):
            raise GuardError("Schema-qualified table names (e.g. main.x) are not allowed.")
        name = table.name.lower()
        if name.startswith("sqlite_"):
            raise GuardError(f"Internal table '{table.name}' is not allowed.")
        if name in _visible_ctes(table):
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


def _is_own_limit(tree: exp.Expression, max_rows: int) -> bool:
    """Whether the outermost LIMIT is exactly ``max_rows`` with no OFFSET, as the guard adds it."""
    limit = tree.args.get("limit")
    if limit is None or tree.args.get("offset") is not None:
        return False
    value = limit.args.get("expression")
    return isinstance(value, exp.Literal) and value.is_int and int(value.this) == max_rows


def check_sql(sql: str, schema: Schema, *, max_rows: int = 1000) -> GuardResult:
    """Validate ``sql``; return the SQL to run, or raise ``GuardError`` with the reason."""
    tree = _parse_one(sql)
    _check_read_only(tree)
    _check_functions(tree)
    tables = _check_tables(tree, schema)
    _check_columns(tree, schema)

    # Always the validated tree, re-rendered: never the caller's text, which may differ from what
    # sqlglot understood (T-39).
    # An outermost `LIMIT max_rows` with no OFFSET is treated as the guard's own: the shown SQL
    # carries it, and it comes back on every rerun (answer reuse, Edit and rerun, follow-up
    # history), so truncation must still be detected (code review, 2026-12-06). A query that asks
    # for exactly max_rows rows is treated the same: "truncated" then means more rows matched.
    base = tree
    if _is_own_limit(tree, max_rows):
        base = tree.copy()
        base.set("limit", None)
    limit_added = base.args.get("limit") is None
    shown = base.limit(max_rows, copy=True) if limit_added else base
    run = base.limit(max_rows + 1, copy=True) if limit_added else base
    return GuardResult(
        sql=shown.sql(dialect=DIALECT),
        run_sql=run.sql(dialect=DIALECT),
        tree=tree,  # as parsed: callers such as validate_rule inspect its LIMIT
        tables=tables,
        limit_added=limit_added,
    )
