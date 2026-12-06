from __future__ import annotations

from contextlib import closing

import pytest

from fsm_assistant.db import execute
from fsm_assistant.guard import GuardError, check_sql

VALID = [
    "SELECT transaction_type, COUNT(*) AS n FROM transactions GROUP BY transaction_type",
    "select count(*) from transactions where date >= '2019-08-01'",
    "WITH x AS (SELECT card_id, COUNT(*) AS n FROM transactions GROUP BY card_id) "
    "SELECT * FROM x WHERE n > 2",
    "SELECT c.card_brand, AVG(f.is_fraud) AS rate FROM transactions t "
    "JOIN cards c ON c.id = t.card_id JOIN fraud_labels f ON f.transaction_id = t.id "
    "GROUP BY c.card_brand HAVING rate > 0",
    "SELECT * FROM transactions WHERE card_id IN (SELECT id FROM cards WHERE card_on_dark_web = 1)",
    "SELECT strftime('%Y-%m', t.date) AS month, COUNT(*) FROM transactions t GROUP BY month",
    "SELECT m.name, mc.description FROM merchants m JOIN mcc_codes mc ON mc.mcc = m.mcc",
    "SELECT id FROM transactions UNION SELECT id FROM cards",
    "SELECT * FROM (SELECT card_id, amount_usd_cents / 100.0 AS usd FROM transactions) s "
    "WHERE usd > 5",
    "SELECT * FROM transactions LIMIT 5;",
]


@pytest.mark.parametrize("sql", VALID)
def test_accepts_valid_selects(ctx, sql):
    result = check_sql(sql, ctx.schema)
    assert result.sql
    assert "transactions" in result.tables or "merchants" in result.tables


REJECT = {
    "DELETE FROM transactions": "Only SELECT",
    "UPDATE cards SET has_chip = 0": "Only SELECT",
    "INSERT INTO cards (id) SELECT 1": "Only SELECT",
    "DROP TABLE cards": "Only SELECT",
    "CREATE TABLE x AS SELECT * FROM cards": "Only SELECT",
    "REPLACE INTO cards (id) VALUES (1)": "Only SELECT",
    "VACUUM INTO '/tmp/copy.db'": "Only SELECT",
    "PRAGMA table_info(cards)": "Only SELECT",
    "ATTACH DATABASE '/tmp/x.db' AS x": "Only SELECT",
    "SELECT 1; DROP TABLE cards": "Exactly one statement",
    "SELECT * FROM cards; SELECT * FROM users": "Exactly one statement",
    "": "Empty SQL",
    "SELECT * FROM sqlite_master": "Internal table 'sqlite_master'",
    "SELECT * FROM sqlite_schema": "Internal table",
    # T-49: a CTE in a subquery must not exempt the same name outside that subquery.
    "SELECT * FROM (WITH sqlite_master AS (SELECT 1) SELECT * FROM sqlite_master) x, "
    "sqlite_master": "Internal table",
    "SELECT * FROM (WITH secrets AS (SELECT 1 AS a) SELECT a FROM secrets) x, secrets": (
        "Unknown table 'secrets'"
    ),
    "SELECT 'abc": "does not parse",  # T-50: a TokenError, not only ParseError
    "SELECT * FROM secrets": "Unknown table 'secrets'",
    "SELECT * FROM main.cards": "Schema-qualified",
    "SELECT * FROM pragma_table_info('cards')": "Table-valued functions",
    "SELECT c.brand FROM cards c": "Unknown column",
    "SELECT nonexistent FROM transactions": "could not be resolved",
    "SELECT load_extension('/tmp/evil')": "load_extension",
    "SELEC * FROM cards": "",  # parse failure; any reason
}


@pytest.mark.parametrize(("sql", "reason"), REJECT.items())
def test_rejects(ctx, sql, reason):
    with pytest.raises(GuardError) as err:
        check_sql(sql, ctx.schema)
    assert reason in err.value.reason


def test_injection_shaped_input_cannot_add_a_statement(ctx):
    # A question-derived literal that tries to close the string and append a write.
    sql = "SELECT * FROM cards WHERE card_brand = 'Visa'; DELETE FROM cards; --'"
    with pytest.raises(GuardError, match="Exactly one statement"):
        check_sql(sql, ctx.schema)


def test_write_nested_in_cte_is_rejected(ctx):
    sql = "WITH d AS (DELETE FROM cards RETURNING id) SELECT * FROM d"
    with pytest.raises(GuardError):
        check_sql(sql, ctx.schema)


def test_forces_limit_when_missing(ctx):
    result = check_sql("SELECT id FROM transactions", ctx.schema, max_rows=50)
    assert result.limit_added
    assert result.sql.endswith("LIMIT 50")


def test_keeps_existing_limit(ctx):
    result = check_sql("SELECT id FROM transactions LIMIT 3;", ctx.schema)
    assert not result.limit_added
    assert result.sql == "SELECT id FROM transactions LIMIT 3"


def test_cte_names_are_not_treated_as_unknown_tables(ctx):
    result = check_sql(
        "WITH big AS (SELECT * FROM transactions) SELECT COUNT(*) FROM big", ctx.schema
    )
    assert result.tables == ["transactions"]


def test_existing_limit_returns_the_rendered_tree_not_the_input(ctx):
    # T-39: with a LIMIT already present the guard used to return the caller's text verbatim.
    result = check_sql("select id from transactions /* note */ limit 3 ;", ctx.schema)
    assert result.sql == "SELECT id FROM transactions /* note */ LIMIT 3"


def test_cte_visible_from_enclosing_scope(ctx):
    # A CTE is usable inside a nested subquery and inside a later CTE of the same WITH.
    sql = (
        "WITH a AS (SELECT id FROM transactions), b AS (SELECT id FROM a) "
        "SELECT * FROM (SELECT id FROM b) s WHERE id IN (SELECT id FROM a)"
    )
    assert check_sql(sql, ctx.schema).tables == ["transactions"]


def test_deep_nesting_is_a_guard_error_not_a_crash(ctx):
    with pytest.raises(GuardError, match="nested too deeply"):
        check_sql("SELECT " + "(" * 300 + "1" + ")" * 300, ctx.schema)


def test_blob_builders_are_refused(ctx):
    for fn in ("zeroblob(1000000000)", "randomblob(1000000000)"):
        with pytest.raises(GuardError, match="not allowed"):
            check_sql(f"SELECT {fn}", ctx.schema)


def _run(ctx, sql: str, max_rows: int):
    """Guard ``sql`` and execute it as the workflow and /api/query do."""
    guarded = check_sql(sql, ctx.schema, max_rows=max_rows)
    with closing(ctx.connect()) as conn:
        return guarded, execute(conn, guarded.run_sql, max_rows=max_rows)


def test_added_limit_runs_one_row_ahead_but_shows_the_cap(ctx):
    guarded = check_sql("SELECT id FROM transactions", ctx.schema, max_rows=50)
    assert guarded.sql.endswith("LIMIT 50")  # what the FSM sees and follow-ups send
    assert guarded.run_sql.endswith("LIMIT 51")  # what runs, so truncation can be seen


def test_implicit_limit_reports_cut_off_results(ctx):
    # The fixture has 26 transactions: more than the cap, so the result is cut off.
    guarded, res = _run(ctx, "SELECT id FROM transactions ORDER BY id", max_rows=10)
    assert guarded.limit_added
    assert res.row_count == 10 and res.truncated


def test_implicit_limit_with_exactly_the_cap_is_not_truncated(ctx):
    guarded, res = _run(ctx, "SELECT id FROM transactions ORDER BY id", max_rows=26)
    assert guarded.limit_added
    assert res.row_count == 26 and not res.truncated


def test_explicit_limit_is_not_reported_as_truncated(ctx):
    guarded, res = _run(ctx, "SELECT id FROM transactions ORDER BY id LIMIT 5", max_rows=10)
    assert not guarded.limit_added and guarded.run_sql == guarded.sql
    assert res.row_count == 5 and not res.truncated


def test_rerunning_the_shown_sql_still_detects_truncation(ctx):
    # The shown SQL carries the guard's LIMIT; reuse, Edit and rerun and follow-ups send it back.
    first = check_sql("SELECT id FROM transactions ORDER BY id", ctx.schema, max_rows=10)
    again, res = _run(ctx, first.sql, max_rows=10)
    assert again.limit_added and again.sql == first.sql
    assert res.row_count == 10 and res.truncated


def test_an_explicit_limit_with_offset_is_the_users(ctx):
    guarded = check_sql("SELECT id FROM transactions LIMIT 10 OFFSET 5", ctx.schema, max_rows=10)
    assert not guarded.limit_added and guarded.run_sql == guarded.sql
