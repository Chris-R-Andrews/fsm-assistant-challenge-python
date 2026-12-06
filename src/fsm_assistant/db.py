"""Read-only SQLite access with a wall-clock cap and a row cap.

Two independent layers keep generated SQL from writing: the connection is opened with a
``mode=ro`` URI (the OS-level file handle is read-only) and ``PRAGMA query_only=ON`` (SQLite
refuses any statement that would change the database). The SQL guard is a third layer in front.
"""

from __future__ import annotations

import sqlite3
import time
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# How many SQLite VM instructions between progress-handler calls. Small enough that the time
# cap is honoured within a few milliseconds, large enough to cost nothing measurable.
_PROGRESS_STEPS = 10_000


class QueryTimeout(Exception):
    """The query ran past its wall-clock cap and was interrupted."""


class DatabaseMissing(FileNotFoundError):
    """The database file does not exist (``make setup`` builds it)."""


class QueryError(Exception):
    """SQLite rejected or failed the query. ``str(e)`` is SQLite's message."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    row_count: int  # rows returned (after the row cap)
    truncated: bool  # more rows existed than the cap allowed
    elapsed_ms: float


MAX_VALUE_BYTES = 1_000_000


def connect_ro(db_path: str | Path) -> sqlite3.Connection:
    """Open ``db_path`` read-only. Raises ``DatabaseMissing`` if it does not exist."""
    path = Path(db_path).resolve()
    if not path.exists():
        raise DatabaseMissing(f"database not found: {path} (run `make setup`)")
    # Percent-encode the path: a '?', '#' or '%' in it would otherwise end or corrupt the URI.
    uri = f"file:{urllib.parse.quote(str(path))}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    # Memory cap: no string or blob over 1 MB (``printf('%0*d', 900000000, 1)`` is one function
    # call the progress handler cannot interrupt, and would allocate ~1 GB).
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    return conn


# SQLite's own sandbox for untrusted SQL (independent of the sqlglot guard): while ``execute``
# runs, the engine allows only reading tables and calling functions. ATTACH, PRAGMA, writes,
# DDL, transactions and anything else are refused by SQLite itself, as are the functions below
# and the ``sqlite_*`` internal tables. Python's sqlite3 also never enables extension loading.
_ALLOWED_ACTIONS = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)
_DENIED_FUNCTIONS = frozenset(
    {
        "load_extension",
        "readfile",
        "writefile",
        "edit",
        "fts3_tokenizer",
        "zeroblob",
        "randomblob",
        "sqlite_version",
        "sqlite_source_id",
        "sqlite_compileoption_get",
        "sqlite_compileoption_used",
    }
)


def _authorize(action: int, arg1: str | None, arg2: str | None, *_: Any) -> int:
    if action not in _ALLOWED_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _DENIED_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ and (arg1 or "").lower().startswith("sqlite_"):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def _jsonable(value: Any) -> Any:
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).hex()
    return value


def execute(
    conn: sqlite3.Connection,
    sql: str,
    params: Sequence[Any] | dict[str, Any] = (),
    *,
    max_rows: int = 1000,
    timeout_s: float = 10.0,
) -> QueryResult:
    """Run one statement with a time cap; return at most ``max_rows`` rows.

    Raises ``QueryTimeout`` past the cap and ``QueryError`` for any SQLite error (including
    attempted writes, which ``query_only`` turns into "attempt to write a readonly database",
    and anything but reading tables, which the authorizer refuses: "not authorized").
    """
    started = time.monotonic()
    deadline = started + timeout_s

    def _progress() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_progress, _PROGRESS_STEPS)
    conn.set_authorizer(_authorize)
    try:
        cur = conn.execute(sql, params)
        columns = [d[0] for d in cur.description] if cur.description else []
        fetched = cur.fetchmany(max_rows + 1)
        cur.close()
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e).lower() and time.monotonic() > deadline:
            raise QueryTimeout(f"query exceeded the {timeout_s:g}s time cap") from e
        raise QueryError(str(e)) from e
    except sqlite3.Error as e:
        raise QueryError(str(e)) from e
    finally:
        conn.set_progress_handler(None, 0)
        conn.set_authorizer(None)

    truncated = len(fetched) > max_rows
    rows = [[_jsonable(v) for v in r] for r in fetched[:max_rows]]
    return QueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=truncated,
        elapsed_ms=round((time.monotonic() - started) * 1000, 1),
    )
