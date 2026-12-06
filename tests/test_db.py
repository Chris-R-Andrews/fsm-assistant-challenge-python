from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from fsm_assistant.db import QueryError, QueryTimeout, connect_ro, execute
from fsm_assistant.schema import describe_for_prompt, load_schema

REPO = Path(__file__).resolve().parents[1]


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO cards (id) VALUES (999)",
        "DELETE FROM transactions",
        "CREATE TABLE t (x)",
        "PRAGMA query_only = OFF",  # even turning the guard off is refused... see below
    ],
)
def test_connection_refuses_writes(fixture_db, sql):
    """The connection itself, without ``execute``'s authorizer: the read-only layers alone."""
    before = _digest(fixture_db)
    with closing(connect_ro(fixture_db)) as conn:
        if sql.startswith("PRAGMA"):
            # The pragma itself may run, but the URI is mode=ro, so a write still fails.
            conn.execute(sql)
            with pytest.raises(sqlite3.Error, match="readonly"):
                conn.execute("DELETE FROM transactions")
        else:
            with pytest.raises(sqlite3.Error, match=r"readonly|read-only|query_only"):
                conn.execute(sql)
    assert _digest(fixture_db) == before


def test_query_only_pragma_is_on(fixture_db):
    with closing(connect_ro(fixture_db)) as conn:
        assert conn.execute("PRAGMA query_only").fetchone()[0] == 1


def test_path_with_uri_special_characters(fixture_db, tmp_path):
    # T-51: the path is percent-encoded into the URI; "?" or "#" would otherwise cut it short.
    import shutil

    odd = tmp_path / "a ?b#c%d"
    odd.mkdir()
    shutil.copy(fixture_db, odd / "x.db")
    with closing(connect_ro(odd / "x.db")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 26


def test_missing_database_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="make setup"):
        connect_ro(tmp_path / "nope.db")


def test_time_cap_interrupts_runaway_query(fixture_db):
    runaway = (
        "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT COUNT(*) FROM r"
    )
    with closing(connect_ro(fixture_db)) as conn:
        with pytest.raises(QueryTimeout, match="time cap"):
            execute(conn, runaway, timeout_s=0.2)
        # The connection is still usable afterwards.
        assert execute(conn, "SELECT COUNT(*) FROM transactions").rows == [[26]]


def test_row_cap_truncates(fixture_db):
    with closing(connect_ro(fixture_db)) as conn:
        res = execute(conn, "SELECT id FROM transactions ORDER BY id", max_rows=10)
    assert res.row_count == 10
    assert res.truncated
    assert res.columns == ["id"]
    assert res.rows[0] == [1]


def test_prompt_schema_is_identical_on_fixture_and_real_database(fixture_db):
    """Recorded LLM responses are keyed by the prompt, so both databases must describe alike."""
    real = REPO / "data" / "data.db"
    if not real.exists():
        pytest.skip("data/data.db not present")
    with closing(sqlite3.connect(f"file:{real}?immutable=1", uri=True)) as conn:
        real_text = describe_for_prompt(load_schema(conn))
    with closing(connect_ro(fixture_db)) as conn:
        fixture_text = describe_for_prompt(load_schema(conn))
    assert fixture_text == real_text


def test_schema_has_check_domains_and_allowlist(ctx):
    tx = ctx.schema.table("transactions")
    assert tx is not None
    by_name = {c.name: c for c in tx.columns}
    assert "Online Transaction" in by_name["transaction_type"].values
    assert "Bad CVV" in by_name["errors"].values
    assert "cents" in by_name["amount_usd_cents"].note
    assert ctx.schema.allowlist["fraud_labels"] == {"transaction_id", "is_fraud"}
    assert "UNLABELLED" in ctx.schema_text


# ---------------------------------------------------------------- engine-level sandbox


@pytest.mark.parametrize(
    "sql",
    [
        "ATTACH DATABASE '/tmp/x.db' AS x",
        "PRAGMA query_only = OFF",
        "SELECT load_extension('/tmp/evil')",
        "SELECT zeroblob(1000000000)",
        "SELECT name FROM sqlite_master",
        "CREATE TEMP TABLE t(x)",
        "BEGIN",
        "VACUUM INTO '/tmp/copy.db'",
    ],
)
def test_execute_refuses_anything_but_reading(fixture_db, sql):
    with closing(connect_ro(fixture_db)) as conn, pytest.raises(QueryError):
        execute(conn, sql)


def test_execute_still_reads_and_the_sandbox_is_lifted_after(fixture_db):
    conn = connect_ro(fixture_db)
    q = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n WHERE i<3) "
    assert execute(conn, q + "SELECT count(*), abs(-1) FROM n").rows == [[3, 1]]
    conn.execute("PRAGMA query_only")  # trusted code on the same connection still works
    conn.close()


def test_execute_caps_value_size(fixture_db):
    """No value over 1 MB: a huge printf yields NULL instead of ~1 GB; doubling a string errors."""
    with closing(connect_ro(fixture_db)) as conn:
        assert execute(conn, "SELECT length(printf('%0*d', 900000000, 1))").rows == [[None]]
        doubling = (
            "WITH RECURSIVE d(s, n) AS (SELECT 'x', 0 UNION ALL SELECT s || s, n + 1 FROM d "
            "WHERE n < 40) SELECT max(length(s)) FROM d"
        )
        with pytest.raises(QueryError, match="too big"):
            execute(conn, doubling)


def test_execute_refuses_version_probes(fixture_db):
    with closing(connect_ro(fixture_db)) as conn, pytest.raises(QueryError):
        execute(conn, "SELECT sqlite_version()")
