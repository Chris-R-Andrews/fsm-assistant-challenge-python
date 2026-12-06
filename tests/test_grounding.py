"""Summary number grounding (T-65): every figure in a summary must be backed by the result."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fsm_assistant.grounding import check_grounding

DEMO = Path(__file__).parent / "fixtures" / "llm_demo"

BRANDS = [
    ["Discover", 20048, 66, 0.0033],
    ["Visa", 289551, 557, 0.0019],
    ["Mastercard", 419004, 660, 0.0016],
    ["Amex", 48736, 77, 0.0016],
]
TYPES = [
    ["Chip Transaction", 823180, 33592411.57],
    ["Swipe Transaction", 196799, 7940945.72],
]
MONTHS = [["2019-01", 76, 6, 7.89], ["2019-08", 62, 13, 20.97], ["2019-09", 60, 9, 15.0]]


def _summary_recordings():
    for path in sorted(DEMO.glob("*.json")):
        fx = json.loads(path.read_text())
        req = fx["request"]
        if list(req["output_config"]["format"]["schema"]["properties"]) == ["summary"]:
            payload = json.loads(req["messages"][0]["content"])
            yield path.name, payload, json.loads(fx["response"]["text"])["summary"]


def test_recorded_demo_summaries_are_mostly_grounded():
    """Real Sonnet summaries (recorded 2026-12-06): 11 of 14 use only result figures; the rest
    state totals or ratios the model derived (351,050 transactions, 4.5x), which the check flags
    by design. Below 10 after a re-recording means the summariser strays: look at the prompt."""
    results = []
    for _name, payload, summary in _summary_recordings():
        extra = [payload["question"], payload.get("sql"), *payload["columns"], payload["row_count"]]
        results.append(check_grounding(summary, payload["rows"], extra=extra))
    assert results and all(g.checked and g.figures for g in results)
    assert sum(not g.ungrounded for g in results) >= 10


def test_demo_set_has_summaries():
    assert len(list(_summary_recordings())) >= 5


@pytest.mark.parametrize(
    ("text", "rows"),
    [
        ("Discover is at 0.33% (66 of 20,048).", BRANDS),  # fraction x100, thousands separators
        ("Visa is about 0.2%.", BRANDS),  # rounded to the precision shown
        ("Chip: 823,180 worth $33,592,411.57.", TYPES),  # values as they are
        ("Chip totals $33,592,411.57.", [["Chip", 3359241157]]),  # cents shown as dollars
        ("From 7.89% in 2019-01 to 20.97% in August 2019.", MONTHS),  # dates and years skipped
        ("Above 15.00% in each of the 3 months, 7 of 8 overall.", MONTHS),  # small counts skipped
        ("Rates near 21% in August.", MONTHS),  # 20.97 rounded to a whole number
    ],
)
def test_grounded_figures(text, rows):
    assert check_grounding(text, rows).ungrounded == []


def test_figures_from_the_question_are_allowed():
    text = "Transactions over $500 average 812 a month."
    assert check_grounding(text, [[812]]).ungrounded == ["500"]
    assert check_grounding(text, [[812]], extra=["Over $500?"]).ungrounded == []


def test_ungrounded_figures_are_listed_once_in_order():
    text = "Discover leads at 0.45% (66 of 21,000); Visa 0.19%; again 0.45%."
    g = check_grounding(text, BRANDS)
    assert g.checked and g.ungrounded == ["0.45", "21,000"]


def test_no_text_is_not_checked():
    assert not check_grounding(None, BRANDS).checked
    assert not check_grounding("", BRANDS).checked


def test_scaled_figures_match_at_their_shown_precision():
    rows = [[2_512_345, 1_480]]
    assert check_grounding("Fraud losses were $2.5M on 1.5k alerts.", rows).ungrounded == []
    assert check_grounding("Losses were $3.1 million.", rows).ungrounded == ["3.1 million"]


def test_days_of_the_month_and_comma_counts():
    g = check_grounding("From Aug 1 to Oct 31 there were 2,000 alerts.", [[1999]])
    assert g.ungrounded == ["2,000"]  # a comma-grouped count is not a year; "31" is a day
    assert g.figures == 1


def test_figures_from_the_sql_are_allowed():
    sql = "SELECT COUNT(*) FROM transactions WHERE amount_usd_cents > 50000"
    assert check_grounding("Fraud over $500: 26 cases.", [[26]], extra=[sql]).ungrounded == []


def test_a_summary_without_figures_counts_none():
    g = check_grounding("No fraud in any category.", [[1]])
    assert g.checked and g.figures == 0
