"""The NL->SQL workflow in replay mode against the fixture database (no network)."""

from __future__ import annotations

from fsm_assistant.llm import LLMClient, ScriptedBackend
from fsm_assistant.nl2sql import ContextTurn, ask
from tests.fixtures.llm_scenarios import ASK_SCENARIOS

SCENARIOS = {s.name: s for s in ASK_SCENARIOS}


def _ask(ctx, name: str):
    sc = SCENARIOS[name]
    return ask(
        ctx,
        sc.question,
        history=[ContextTurn(**h) for h in sc.history],
        summarize=sc.summarize,
    )


def test_happy_path(ctx):
    res = _ask(ctx, "happy")
    assert res.status == "ok"
    assert res.replayed
    assert res.columns == ["transaction_type", "transactions", "total_usd"]
    counts = {row[0]: row[1] for row in res.rows}
    assert counts == {"Chip Transaction": 11, "Online Transaction": 10, "Swipe Transaction": 5}
    assert res.limit_added and res.sql.endswith("LIMIT 1000")
    assert len(res.attempts) == 1 and res.attempts[0].error is None
    assert res.summary and "Chip" in res.summary
    assert res.grounding.checked and res.grounding.ungrounded == []
    assert res.usage.calls == 2  # generate + summarise
    assert res.usage.cost_usd > 0


def test_repair_after_guard_rejection(ctx):
    res = _ask(ctx, "repair_guard")
    assert res.status == "ok"
    assert [a.stage for a in res.attempts] == ["guard", None]
    assert "brand" in res.attempts[0].error
    assert res.columns == ["card_brand", "labelled", "fraud", "fraud_rate"]
    # Inner join: 21 labelled transactions in the fixture (13 + 8), 8 of them fraud (5 + 3).
    assert sum(r[1] for r in res.rows) == 21
    assert sum(r[2] for r in res.rows) == 8
    assert res.assumptions == ["Unlabelled transactions are excluded from the rate."]
    assert res.usage.calls == 3


def test_repair_after_sqlite_error(ctx):
    res = _ask(ctx, "repair_sqlite")
    assert res.status == "ok"
    assert res.attempts[0].stage == "execute"
    assert "no such function" in res.attempts[0].error.lower()
    assert res.summary is None  # summarize=False
    assert not res.grounding.checked


def test_clarification_runs_no_sql(ctx):
    res = _ask(ctx, "clarify")
    assert res.status == "needs_clarification"
    assert "definition of suspicious" in res.clarifying_question
    assert res.sql is None and res.attempts == []


def test_unanswerable_runs_no_sql_and_says_what_is_missing(ctx):
    res = _ask(ctx, "unanswerable")
    assert res.status == "unanswerable"
    assert "chargeback" in res.missing.lower()
    assert res.clarifying_question is None
    assert res.sql is None and res.attempts == [] and res.rows == []
    assert res.base_rate is None


def test_a_question_about_the_method_is_explained_without_sql(ctx):
    res = _ask(ctx, "explained")
    assert res.status == "explained"
    assert "holdout" in res.explanation
    assert res.sql is None and res.attempts == [] and res.rows == []
    assert res.summary is None and res.base_rate is None


def test_explain_only_with_sql_records_the_sql_and_does_not_run_it(ctx, fixture_db):
    from fsm_assistant.nl2sql import STOP_FLAG_SQL

    before = fixture_db.read_bytes()
    reply = {**GOOD_SQL, "sql": "DELETE FROM transactions", "explain_only": True}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([reply]))
    res = ask(ctx, "what is a rule?", summarize=False)
    assert res.status == "explained" and res.sql is None
    assert [(a.error, a.stage) for a in res.attempts] == [(STOP_FLAG_SQL, "output")]
    assert fixture_db.read_bytes() == before


def test_explain_only_with_no_text_is_retried(ctx):
    empty = {**GOOD_SQL, "sql": "", "explanation": "", "explain_only": True}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([empty, GOOD_SQL]))
    res = ask(ctx, "what is lift?", summarize=False)
    assert res.status == "ok"
    assert res.attempts[0].stage == "output" and "explain_only" in res.attempts[0].error


def test_unanswerable_without_missing_text_gets_a_default(ctx):
    reply = {**GOOD_SQL, "sql": "", "cannot_answer": True, "missing": None}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([reply]))
    res = ask(ctx, "chargebacks?", summarize=False)
    assert res.status == "unanswerable" and res.missing


def test_sql_sent_with_a_stop_flag_is_recorded_not_run(ctx, fixture_db):
    from fsm_assistant.nl2sql import STOP_FLAG_SQL

    before = fixture_db.read_bytes()
    reply = {**GOOD_SQL, "sql": "DROP TABLE transactions", "needs_clarification": True}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([reply]))
    res = ask(ctx, "drop it?", summarize=False)
    assert res.status == "needs_clarification" and res.sql is None
    assert [(a.sql, a.error, a.stage) for a in res.attempts] == [
        ("DROP TABLE transactions", STOP_FLAG_SQL, "output")
    ]
    assert fixture_db.read_bytes() == before


def test_cannot_answer_wins_over_clarification(ctx):
    reply = {
        **GOOD_SQL,
        "sql": "",
        "cannot_answer": True,
        "missing": "No chargeback data.",
        "needs_clarification": True,
        "clarifying_question": "Which month?",
    }
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([reply]))
    res = ask(ctx, "chargebacks?", summarize=False)
    assert res.status == "unanswerable" and res.missing == "No chargeback data."
    assert res.clarifying_question is None and res.attempts == []


def test_guard_holds_when_the_model_keeps_writing(ctx, fixture_db):
    before = fixture_db.read_bytes()
    res = _ask(ctx, "always_unsafe")
    assert res.status == "failed"
    assert len(res.attempts) == 3  # first try + 2 repairs, then stop
    assert all(a.stage == "guard" for a in res.attempts)
    assert "Only SELECT" in res.error
    assert fixture_db.read_bytes() == before


def test_refusal_is_reported(ctx):
    res = _ask(ctx, "refused")
    assert res.status == "refused"
    assert res.refusal_category == "cyber"
    assert res.sql is None


def test_followup_uses_history(ctx):
    res = _ask(ctx, "followup")
    assert res.status == "ok"
    assert res.columns == ["month", "transaction_type", "transactions"]


def test_repairs_are_capped(ctx, settings):
    bad = {**GOOD_SQL, "sql": "SELECT nope FROM transactions", "explanation": ""}
    backend = ScriptedBackend([bad] * 5)
    ctx.llm = LLMClient(mode="live", backend=backend)
    res = ask(ctx, "anything", summarize=False)
    assert res.status == "failed"
    assert len(res.attempts) == 1 + settings.max_repairs
    assert backend.remaining == 5 - (1 + settings.max_repairs)


def test_unknown_question_in_replay_mode_raises_no_recording(ctx):
    import pytest

    from fsm_assistant.llm import NoRecording

    with pytest.raises(NoRecording):
        ask(ctx, "a question nobody recorded")


GOOD_SQL = {
    "sql": "SELECT COUNT(*) AS n FROM transactions",
    "explanation": "Counts rows.",
    "assumptions": [],
    "needs_clarification": False,
    "clarifying_question": "",
}


def test_non_string_sql_is_an_output_failure_then_repaired(ctx):
    # T-41: a number (or other non-string) in "sql" used to raise AttributeError -> HTTP 500.
    bad = {**GOOD_SQL, "sql": 42, "explanation": None, "assumptions": "one assumption"}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([bad, GOOD_SQL]))
    res = ask(ctx, "how many?", summarize=False)
    assert res.status == "ok"
    assert res.attempts[0].stage == "output" and "not a string" in res.attempts[0].error
    assert res.rows == [[26]]


def test_null_text_fields_are_coerced(ctx):
    out = {**GOOD_SQL, "explanation": None, "assumptions": None}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([out]))
    res = ask(ctx, "how many?", summarize=False)
    assert res.status == "ok" and res.explanation == "" and res.assumptions == []


def test_summary_replayed_flag_is_ored_in(ctx):
    # T-51: a replayed summary call marks the whole answer as replayed.
    from dataclasses import replace

    from fsm_assistant import prompts

    inner = LLMClient(mode="live", backend=ScriptedBackend([GOOD_SQL, {"summary": "26 rows."}]))

    class SummaryReplayed:
        def call(self, **kw):
            out = inner.call(**kw)
            return replace(out, replayed=kw["schema"] is prompts.SUMMARY_OUTPUT_SCHEMA)

    ctx.llm = SummaryReplayed()
    res = ask(ctx, "how many?")
    assert res.summary == "26 rows."
    assert res.replayed


def test_summary_figures_not_in_the_rows_are_flagged(ctx):
    # T-65: a figure the rows do not hold is reported on the answer, not removed.
    summary = {"summary": "26 transactions in total; 41.5% are fraud, about $1,234."}
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([GOOD_SQL, summary]))
    res = ask(ctx, "how many?")
    assert res.grounding.checked
    assert res.grounding.ungrounded == ["41.5", "1,234"]
