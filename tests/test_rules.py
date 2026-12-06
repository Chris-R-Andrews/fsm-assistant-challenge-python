"""Rule validation and scoring on the fixture database.

Expected numbers are worked out by hand from ``tests/fixtures/fixture_db.py`` TRANSACTIONS:

Window totals
  discovery (ids 1-16): 16 transactions, 13 labelled (6, 9, 14 unlabelled), 5 fraud (2,4,10,15,16)
  holdout  (ids 17-26): 10 transactions,  8 labelled (20, 25 unlabelled),   3 fraud (17,23,24)

Rule A: amount_usd_cents > 50000
  discovery flags 2(F) 4(F) 6(?) 8(ok) 10(F) 12(ok) 15(F)  -> alerts 7, labelled 6, caught 4
      precision 4/6, recall 4/5, base 5/13, lift (4/6)/(5/13) = 52/30
      (16 is 40000: not flagged, so it is the missed fraud)
  holdout flags 17(F) 19(ok) 20(?) 24(F)                    -> alerts 4, labelled 3, caught 2
      precision 2/3, recall 2/3, base 3/8, lift (2/3)/(3/8) = 16/9

Rule B: online AND card on dark web (cards 2 and 3)
  discovery flags 4(F) 6(?) 10(F) 14(?) 15(F) -> alerts 5, labelled 3, caught 3
      precision 1, recall 3/5, lift 1/(5/13) = 13/5
  holdout flags 19(ok) 23(F)                  -> alerts 2, labelled 2, caught 1
      precision 1/2, recall 1/3, lift (1/2)/(3/8) = 4/3
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from fsm_assistant.rules import (
    DOES_NOT_HOLD_UP,
    HOLDS_UP,
    RuleError,
    WindowScore,
    evaluate_rule,
    judge,
    normalise_clause,
    propose_rule,
    validate_rule,
)
from tests.fixtures.llm_scenarios import DARK_WEB_ONLINE, LARGE_CHIP, PROPOSE_SCENARIOS

PROPOSALS = {s.name: s for s in PROPOSE_SCENARIOS}


def _w(ev, name):
    return next(w for w in ev.windows if w.name == name)


def test_amount_rule_scores(ctx):
    ev = evaluate_rule(ctx, "amount_usd_cents > 50000")
    d, h = _w(ev, "discovery"), _w(ev, "holdout")

    assert (d.transactions, d.labelled, d.fraud) == (16, 13, 5)
    assert (d.alerts, d.labelled_alerts, d.unlabelled_alerts, d.fraud_caught) == (7, 6, 1, 4)
    assert d.precision == pytest.approx(4 / 6, abs=1e-5)
    assert d.recall == pytest.approx(4 / 5)
    assert d.base_rate == pytest.approx(5 / 13, abs=1e-5)
    assert d.lift == pytest.approx(52 / 30, abs=1e-3)
    assert d.alert_rate == pytest.approx(7 / 16)
    assert d.alerts_per_day == round(7 / 212, 2)  # 2019-01-01..2019-08-01 is 212 days

    assert (h.transactions, h.labelled, h.fraud) == (10, 8, 3)
    assert (h.alerts, h.labelled_alerts, h.unlabelled_alerts, h.fraud_caught) == (4, 3, 1, 2)
    assert h.precision == pytest.approx(2 / 3, abs=1e-5)
    assert h.recall == pytest.approx(2 / 3, abs=1e-5)
    assert h.lift == pytest.approx(16 / 9, abs=1e-3)

    # Sample rows come from the holdout window, oldest first.
    assert [r[0] for r in ev.sample_rows] == [17, 19, 20, 24]


def test_subquery_rule_scores(ctx):
    ev = evaluate_rule(ctx, DARK_WEB_ONLINE)
    d, h = _w(ev, "discovery"), _w(ev, "holdout")
    assert (d.alerts, d.labelled_alerts, d.fraud_caught) == (5, 3, 3)
    assert d.precision == 1.0
    assert d.recall == pytest.approx(3 / 5)
    assert d.lift == pytest.approx(13 / 5, abs=1e-3)
    assert (h.alerts, h.labelled_alerts, h.fraud_caught) == (2, 2, 1)
    assert h.precision == 0.5
    assert h.recall == pytest.approx(1 / 3, abs=1e-5)
    assert h.lift == pytest.approx(4 / 3, abs=1e-3)
    assert any("noisy" in w for w in ev.warnings)


def test_rule_with_no_alerts_has_no_precision(ctx):
    ev = evaluate_rule(ctx, "amount_usd_cents > 99999999")
    for w in ev.windows:
        assert w.alerts == 0 and w.precision is None and w.lift is None and w.recall == 0.0
    # T-64: a distinct warning per window, and not the noisy-precision one.
    assert ev.warnings == [
        "The rule flags no transactions in the discovery window: nothing to measure.",
        "The rule flags no transactions in the holdout window: nothing to measure.",
    ]
    assert ev.verdict.label == DOES_NOT_HOLD_UP
    assert ev.verdict.reasons == ["No alerts in the holdout window."]


def test_verdict_on_scored_rules(ctx):
    # Rule A keeps precision and recall but its holdout lift is 16/9 < 2.
    v = evaluate_rule(ctx, "amount_usd_cents > 50000").verdict
    assert (v.holds, v.label) == (False, DOES_NOT_HOLD_UP)
    assert v.reasons == ["Holdout lift 1.78× < 2×."]
    # Rule B loses precision (1 -> 1/2) and recall (3/5 -> 1/3) and lift (4/3).
    v = evaluate_rule(ctx, DARK_WEB_ONLINE).verdict
    assert not v.holds and len(v.reasons) == 3


def _win(name, **kw):
    base = dict(
        name=name, start="", end_exclusive="", transactions=1000, labelled=900, fraud=90,
        alerts=100, labelled_alerts=90, unlabelled_alerts=10, fraud_caught=45,
        precision=0.5, recall=0.5, base_rate=0.1, lift=5.0, alert_rate=0.1, alerts_per_day=1.0,
    )  # fmt: skip
    return WindowScore(**{**base, **kw})


def test_verdict_thresholds_match_the_frontend_rule():
    d = _win("discovery")
    v = judge(d, _win("holdout", precision=0.4, recall=0.4, lift=2.0))  # exactly 80%, exactly 2x
    assert (v.holds, v.label) == (True, HOLDS_UP) and len(v.reasons) == 3
    assert not judge(d, _win("holdout", precision=0.39)).holds
    assert not judge(d, _win("holdout", recall=0.39)).holds
    assert not judge(d, _win("holdout", lift=1.99)).holds
    assert not judge(d, _win("holdout", lift=None)).holds
    assert not judge(d, _win("holdout", fraud_caught=0)).holds
    assert not judge(replace(d, precision=None), _win("holdout")).holds


def test_where_prefix_and_semicolon_are_tolerated(ctx):
    assert validate_rule(ctx, "WHERE amount_usd_cents > 5;") == "amount_usd_cents > 5"


@pytest.mark.parametrize(
    "clause",
    [
        "WHERE\namount_usd_cents > 5",  # T-40: any whitespace after WHERE
        "where\tamount_usd_cents > 5",
        "  Where amount_usd_cents > 5 ;",
        "amount_usd_cents > 5 -- a trailing comment",
        "WHERE amount_usd_cents > 5 /* note */",
    ],
)
def test_where_prefix_and_comments_are_normalised(ctx, clause):
    assert validate_rule(ctx, clause) == "amount_usd_cents > 5"


def test_where_inside_an_identifier_is_kept(ctx):
    # "WHERE" is stripped only as a whole word.
    assert normalise_clause("whereabouts = 1") == "whereabouts = 1"


@pytest.mark.parametrize("clause", ["1=1) OR (1=1", "1) OR (1"])
def test_clause_cannot_escape_the_date_window(ctx, clause):
    # T-38: the raw text used to be pasted into "... AND (<clause>)", closing the parentheses
    # early so the date filter applied to one branch only: every row of the table was flagged.
    ev = evaluate_rule(ctx, clause)
    d, h = _w(ev, "discovery"), _w(ev, "holdout")
    assert (d.alerts, h.alerts) == (d.transactions, h.transactions) == (16, 10)
    assert ev.where_clause in ("(1 = 1) OR (1 = 1)", "(1) OR (1)")


def test_scoring_timeout_is_one_budget(ctx, monkeypatch):
    # T-51: the three scoring queries share rule_timeout_s rather than getting it each.
    from dataclasses import replace

    from fsm_assistant import rules

    caps: list[float] = []
    real = rules.execute

    def spy(conn, sql, params=(), *, max_rows, timeout_s):
        caps.append(timeout_s)
        return real(conn, sql, params, max_rows=max_rows, timeout_s=timeout_s)

    rules.warm_window_totals(ctx)  # cached totals: only the three scoring queries remain
    monkeypatch.setattr(rules, "execute", spy)
    ctx.settings = replace(ctx.settings, rule_timeout_s=5.0)
    evaluate_rule(ctx, "amount_usd_cents > 50000")
    assert len(caps) == 3 and all(c <= 5.0 for c in caps)
    assert caps == sorted(caps, reverse=True)


def test_scoring_reports_a_spent_budget(ctx, monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    from fsm_assistant import rules

    clock = iter([0.0] + [100.0] * 20)  # the budget is spent before the first query
    monkeypatch.setattr(rules, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    ctx.settings = replace(ctx.settings, rule_timeout_s=5.0)
    with pytest.raises(RuleError, match="5s time budget"):
        evaluate_rule(ctx, "amount_usd_cents > 50000")


@pytest.mark.parametrize(
    ("clause", "reason"),
    [
        ("", "empty"),
        ("amount > 500", "could not be resolved"),
        ("id IN (SELECT transaction_id FROM fraud_labels WHERE is_fraud = 1)", "fraud_labels"),
        ("1=1) UNION SELECT id FROM cards WHERE (1=1", "single boolean condition"),
        ("1=1) ORDER BY (1", "single boolean condition"),
        # The trailing "--" can no longer comment out the wrapper's ")", so this fails to parse.
        ("1=1); DELETE FROM transactions; --", "does not parse"),
        ("card_id IN (SELECT id FROM sqlite_master)", "Internal table"),
    ],
)
def test_invalid_rules_are_rejected(ctx, clause, reason):
    with pytest.raises(RuleError) as err:
        evaluate_rule(ctx, clause)
    assert reason.lower() in err.value.reason.lower()


def test_propose_happy_path(ctx):
    sc = PROPOSALS["ok"]
    prop = propose_rule(ctx, sc.insight)
    assert prop.status == "ok"
    assert prop.where_clause == LARGE_CHIP
    assert prop.evaluation is not None
    # Fixture DB: only id 12 (chip, 51000, not fraud) is flagged, in discovery; none in holdout.
    d, h = _w(prop.evaluation, "discovery"), _w(prop.evaluation, "holdout")
    assert (d.alerts, d.fraud_caught, h.alerts) == (1, 0, 0)
    assert "chip" in prop.rationale
    assert prop.replayed
    assert prop.hand_authored  # the test fixtures are hand-authored: usage is a placeholder


def test_propose_repairs_a_label_leak(ctx):
    sc = PROPOSALS["repair"]
    prop = propose_rule(ctx, sc.insight)
    assert prop.status == "ok"
    assert "fraud_labels" in prop.attempts[0]["error"]
    assert prop.where_clause == "amount_usd_cents > 50000"
    assert _w(prop.evaluation, "discovery").fraud_caught == 4
    assert prop.usage.calls == 2


def test_propose_non_string_where_clause_is_an_output_failure(ctx):
    # T-41: a non-string where_clause used to raise AttributeError (an HTTP 500).
    from fsm_assistant.llm import LLMClient, ScriptedBackend

    good = {
        "where_clause": "amount_usd_cents > 50000",
        "rationale": None,
        "assumptions": None,
        "needs_clarification": False,
        "clarifying_question": "",
    }
    ctx.llm = LLMClient(mode="live", backend=ScriptedBackend([{**good, "where_clause": 7}, good]))
    prop = propose_rule(ctx, "large amounts")
    assert prop.status == "ok"
    assert "not a string" in prop.attempts[0]["error"]
    assert prop.rationale == "" and prop.assumptions == []


def test_the_prompt_method_notes_quote_the_verdict_thresholds():
    # The SQL prompt explains the verdict in words ("explained" answers); a threshold change in
    # rules.py must change that text too (then `make fixtures` and a demo re-record).
    from fsm_assistant import prompts, rules

    text = prompts.SQL_INSTRUCTIONS
    assert f"at least {rules.RETENTION:.0%} of its discovery precision and recall" in text
    assert f"holdout lift is at least {rules.MIN_LIFT:g}x" in text
