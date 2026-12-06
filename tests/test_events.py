"""Usage event log: the logger, the API logging each event, and the online-metrics report."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from evals.online import _clean, compute, drop_replay, load_events, main, render
from fsm_assistant.api import create_app
from fsm_assistant.config import Settings
from fsm_assistant.events import EventLog
from tests.fixtures.llm_scenarios import ASK_SCENARIOS, PROPOSE_SCENARIOS

# --- the logger -------------------------------------------------------------------------------


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_logger_off_writes_nothing(tmp_path):
    EventLog(None).log("answer_returned", "s1", status="ok")
    assert list(tmp_path.iterdir()) == []


def test_logger_whitelists_fields_and_types(tmp_path):
    path = tmp_path / "sub" / "events.jsonl"
    log = EventLog(path)
    log.log(
        "answer_returned",
        "s1",
        status="ok",
        rows=[[1, 2]],  # not whitelisted: result rows must never reach the log
        card_number="4111",
        repairs="2",  # wrong type: dropped
        replayed=True,
        question="q" * 5000,
    )
    log.log("made_up_type", "s1", status="ok")  # unknown type: no line
    [e] = read(path)
    assert set(e) == {"ts", "session_id", "type", "status", "replayed", "question"}
    assert e["session_id"] == "s1" and e["type"] == "answer_returned"
    assert len(e["question"]) == 4000


def test_logger_missing_session_is_null(tmp_path):
    log = EventLog(tmp_path / "e.jsonl")
    log.log("rule_saved", None, where_clause="amount_usd_cents > 1")
    assert read(tmp_path / "e.jsonl")[0]["session_id"] is None


def test_logger_write_failure_never_raises(tmp_path, caplog):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    EventLog(blocker / "events.jsonl").log("answer_returned", "s", status="ok")  # parent is a file
    assert "event log write failed" in caplog.text


def test_settings_events_path(monkeypatch, tmp_path):
    monkeypatch.setenv("FSM_EVENTS_PATH", "")
    assert Settings.from_env().events_path is None
    monkeypatch.setenv("FSM_EVENTS_PATH", str(tmp_path / "e.jsonl"))
    assert Settings.from_env().events_path == tmp_path / "e.jsonl"
    monkeypatch.delenv("FSM_EVENTS_PATH")
    assert Settings.from_env().events_path.name == "events.jsonl"
    assert Settings().events_path is None  # tests construct Settings directly: off by default


# --- the API logs each event ------------------------------------------------------------------


@pytest.fixture
def logged(settings, tmp_path):
    path = tmp_path / "events.jsonl"
    app = create_app(replace(settings, events_path=path), frontend_dist=tmp_path / "no-dist")
    return TestClient(app), path


SESSION = {"X-FSM-Session": "sess-1"}


def test_api_logs_answer_edit_propose_evaluate_saved(logged):
    client, path = logged
    sc = ASK_SCENARIOS[0]
    ans = client.post("/api/ask", json={"question": sc.question}, headers=SESSION).json()
    client.post("/api/query", json={"sql": "SELECT 1 AS n"}, headers=SESSION)  # not an edit
    client.post(
        "/api/query", json={"sql": "SELECT 2 AS n", "from_sql": ans["sql"]}, headers=SESSION
    )
    client.post("/api/rules/evaluate", json={"where_clause": "amount_usd_cents > 50000"})
    prop = PROPOSE_SCENARIOS[0]
    client.post("/api/rules/propose", json={"insight": prop.insight}, headers=SESSION)
    r = client.post(
        "/api/events",
        json={"type": "rule_saved", "where_clause": "amount_usd_cents > 1", "status": "Candidate"},
        headers=SESSION,
    )
    assert r.status_code == 204

    by_type = {e["type"]: e for e in read(path)}
    assert [e["type"] for e in read(path)] == [
        "answer_returned",
        "sql_edited",
        "rule_evaluated",
        "rule_proposed",
        "rule_saved",
    ]
    a = by_type["answer_returned"]
    assert a["session_id"] == "sess-1" and a["status"] == "ok" and a["sql"] == ans["sql"]
    assert a["question"] == sc.question and a["repairs"] == 0 and a["cost_usd"] >= 0
    assert a["row_count"] == ans["row_count"] and "rows" not in a
    assert by_type["sql_edited"]["from_sql"] == ans["sql"]
    assert by_type["rule_evaluated"]["session_id"] is None  # no header: null
    assert {"precision", "recall", "alerts"} <= set(by_type["rule_evaluated"])
    assert by_type["rule_proposed"]["status"] == "ok" and by_type["rule_proposed"]["where_clause"]
    assert by_type["rule_saved"]["status"] == "Candidate"


def test_events_endpoint_is_strict(logged):
    client, path = logged
    good = {"type": "rule_saved", "where_clause": "x > 1", "status": "Draft"}
    assert client.post("/api/events", json={**good, "type": "answer_returned"}).status_code == 422
    assert client.post("/api/events", json={**good, "rows": [[1]]}).status_code == 422
    assert client.post("/api/events", json={**good, "status": "Hacked"}).status_code == 422
    assert not path.exists()


def test_api_works_with_logging_off_and_broken(settings, tmp_path):
    (tmp_path / "f").write_text("x")
    for events_path in (None, tmp_path / "f" / "events.jsonl"):  # off; unwritable
        app = create_app(replace(settings, events_path=events_path), frontend_dist=tmp_path / "n")
        r = TestClient(app).post("/api/ask", json={"question": ASK_SCENARIOS[0].question})
        assert r.status_code == 200 and r.json()["status"] == "ok"


# --- the metrics, on a hand-written event file ------------------------------------------------


def ev(ts, session, type, **f):
    return {"ts": f"2026-12-01T10:{ts}:00+00:00", "session_id": session, "type": type, **f}


EVENTS = [
    # session A: 4 answers (ok x2, clarification, failed w/ repair), 1 edit, 2 proposals, 1 save
    ev(
        "00",
        "A",
        "answer_returned",
        status="ok",
        sql="S1",
        repairs=0,
        latency_ms=2000,
        cost_usd=0.1,
    ),
    ev(
        "01",
        "A",
        "answer_returned",
        status="ok",
        sql="S2",
        repairs=1,
        latency_ms=4000,
        cost_usd=0.2,
    ),
    ev(
        "02",
        "A",
        "answer_returned",
        status="needs_clarification",
        repairs=0,
        latency_ms=1000,
        cost_usd=0.05,
    ),
    ev(
        "03",
        "A",
        "answer_returned",
        status="failed",
        sql="S3",
        repairs=2,
        latency_ms=9000,
        cost_usd=0.4,
    ),
    ev("04", "A", "sql_edited", from_sql="S1", sql="S1b"),
    ev("05", "A", "sql_edited", from_sql="S1", sql="S1c"),  # same answer edited twice: counts once
    ev("06", "A", "rule_proposed", status="ok", where_clause="x > 1", cost_usd=0.3, latency_ms=100),
    ev(
        "07",
        "A",
        "rule_proposed",
        status="ok",
        where_clause="x  >  2",
        cost_usd=0.1,
        latency_ms=100,
    ),
    ev("10", "A", "rule_saved", where_clause="x > 1", status="Candidate"),  # 10 min after start
    ev("11", "A", "rule_saved", where_clause="x > 1", status="Draft"),  # re-save: counts once
    ev("12", "A", "rule_saved", where_clause="hand > 9", status="Draft"),  # no proposal
    # session B: 1 refusal, 1 ok answer with the same SQL as A's (must not be confused), no save
    ev("00", "B", "answer_returned", status="refused", repairs=0, latency_ms=500, cost_usd=0.01),
    ev(
        "01",
        "B",
        "answer_returned",
        status="ok",
        sql="S1",
        repairs=0,
        latency_ms=3000,
        cost_usd=0.2,
    ),
    ev("02", "B", "rule_proposed", status="failed", cost_usd=0.0),
]


def test_metrics_known_answers():
    m = compute(clean(EVENTS))
    assert m["sessions"] == 2 and m["answers"] == 6 and m["proposals_ok"] == 2
    assert m["rule_acceptance"] == pytest.approx(1 / 2)
    assert m["sql_edit_rate"] == pytest.approx(1 / 3)  # 3 ok answers (A:S1, A:S2, B:S1), 1 edited
    assert m["sql_edit_by_status"]["ok"] == {
        "answers": 3,
        "edited": 1,
        "rate": pytest.approx(1 / 3),
    }
    assert m["sql_edit_by_status"]["failed"]["edited"] == 0
    assert m["median_seconds_to_first_saved_rule"] == 600 and m["sessions_with_saved_rule"] == 1
    assert m["status_rates"] == {
        "explained": 0.0,
        "needs_clarification": pytest.approx(1 / 6),
        "unanswerable": 0.0,
        "error": 0.0,
        "refused": pytest.approx(1 / 6),
        "failed": pytest.approx(1 / 6),
    }
    assert m["repair_rate"] == pytest.approx(2 / 6)
    assert m["median_latency_ms"] == 2500  # 500 1000 2000 3000 4000 9000
    assert m["total_cost_usd"] == pytest.approx(1.36)
    assert m["median_cost_per_session_usd"] == pytest.approx(
        (1.15 + 0.21) / 2 - 0.005 * 0
    )  # A 1.15, B 0.21


def test_report_cli(tmp_path, capsys):
    events, out = tmp_path / "e.jsonl", tmp_path / "r.md"
    lines = [json.dumps(e) for e in EVENTS] + ["not json", ""]
    events.write_text("\n".join(lines))
    loaded, bad = load_events(events)
    assert len(loaded) == len(EVENTS) and bad == 1
    assert "| Rule acceptance" in render(compute(loaded), bad)
    assert main(["--events", str(events), "--out", str(out)]) == 0
    assert "# Online metrics" in out.read_text()
    assert "50%" in capsys.readouterr().out


def test_report_with_no_events(tmp_path, capsys):
    out = tmp_path / "r.md"
    assert main(["--events", str(tmp_path / "missing.jsonl"), "--out", str(out)]) == 0
    assert "No events" in capsys.readouterr().out and not out.exists()
    (tmp_path / "empty.jsonl").write_text("")
    assert main(["--events", str(tmp_path / "empty.jsonl"), "--out", str(out)]) == 0


def clean(events):
    return [_clean(e) for e in events]


def test_acceptance_is_tied_to_proposals():
    m = compute(clean(EVENTS))
    assert m["rule_acceptance"] == pytest.approx(1 / 2)  # x>1 accepted; x>2 not; B's was failed
    assert m["rules_accepted"] == 1 and m["rules_saved_without_proposal"] == 1


def test_unicode_line_separators_do_not_split_events(tmp_path):
    path = tmp_path / "e.jsonl"
    EventLog(path).log("answer_returned", "s", question="a\u2028b\u2029c\x85d", status="ok")
    EventLog(path).log("answer_returned", "s", question="e", status="ok")
    events, bad = load_events(path)
    assert bad == 0 and len(events) == 2 and events[0]["question"] == "a\u2028b\u2029c\x85d"


def test_malformed_but_parseable_lines_are_skipped(tmp_path):
    good = ev("00", "A", "answer_returned", status="ok")
    naive = {**good, "ts": "2026-12-01T10:05:00"}  # naive ts is read as UTC, not a crash
    bad_lines = [
        {**good, "type": ["x"]},
        {**good, "type": "nope"},
        {**good, "session_id": 5},
        {**good, "repairs": "2"},
        {**good, "cost_usd": "free"},
        {**good, "ts": "yesterday"},
        {"type": "answer_returned"},
    ]
    path = tmp_path / "e.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in [good, naive, *bad_lines]))
    events, bad = load_events(path)
    assert len(events) == 2 and bad == len(bad_lines)
    compute(events)  # mixed naive and aware ts no longer crash


def test_replayed_sessions_excluded_by_default(tmp_path):
    es = [
        ev("00", "R", "answer_returned", status="ok", replayed=True, sql="S"),
        ev("01", "R", "rule_saved", where_clause="x", status="Draft"),
        ev("02", "L", "answer_returned", status="ok", sql="T", replayed=False),
    ]
    assert [e["session_id"] for e in drop_replay(clean(es))] == ["L"]
    path, out = tmp_path / "e.jsonl", tmp_path / "r.md"
    path.write_text("\n".join(json.dumps(e) for e in es))
    assert main(["--events", str(path), "--out", str(out)]) == 0
    assert "2 replayed events excluded" in out.read_text()
    assert main(["--events", str(path), "--out", str(out), "--include-replay"]) == 0
    assert "3 events from 2 sessions" in out.read_text()


def test_edit_rate_counts_distinct_answers_on_both_sides():
    es = [
        ev("00", "A", "answer_returned", status="ok", sql="S"),
        ev("01", "A", "answer_returned", status="ok", sql="S"),  # asked twice: one answer
        ev("02", "A", "sql_edited", from_sql="S", ok=False),
        ev("03", "A", "sql_edited", from_sql="S", ok=True),
    ]
    m = compute(clean(es))
    assert m["sql_edit_by_status"]["ok"]["answers"] == 1 and m["sql_edit_rate"] == 1.0


def test_failed_requests_are_logged(logged):
    client, path = logged
    r = client.post(
        "/api/query", json={"sql": "DELETE FROM transactions", "from_sql": "S"}, headers=SESSION
    )
    assert r.status_code == 400
    r = client.post("/api/ask", json={"question": "never recorded zzz"}, headers=SESSION)
    assert r.status_code == 404  # replay mode, no recording
    edit, ans = read(path)
    assert edit["type"] == "sql_edited" and edit["ok"] is False
    assert ans["type"] == "answer_returned" and ans["status"] == "error"
    assert ans["replayed"] is True  # an unrecorded replay question is left out of real metrics


def test_events_endpoint_rejects_non_finite_numbers(logged):
    client, path = logged
    body = '{"type":"rule_saved","where_clause":"x > 1","status":"Draft","precision":NaN}'
    r = client.post("/api/events", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422 and not path.exists()


def test_logger_drops_non_finite_and_escapes_non_ascii(tmp_path):
    path = tmp_path / "e.jsonl"
    EventLog(path).log("rule_saved", "s", where_clause="é\u2028", precision=float("inf"))
    raw = path.read_text()
    assert "\u2028" not in raw and "precision" not in raw and raw.count("\n") == 1


def test_report_skips_replay_filter_safely_without_session_key(tmp_path):
    path = tmp_path / "e.jsonl"
    path.write_text(
        '{"ts":"2026-12-06T00:00:00+00:00","type":"answer_returned","status":"ok"}\n'
        '{"ts":"2026-12-06T00:00:01+00:00","session_id":"s","type":"answer_returned",'
        '"status":"ok","replayed":true}\n'
    )
    events, _bad = load_events(path)
    assert len(drop_replay(events)) == 1


def test_api_logs_an_unanswerable_answer(logged):
    client, path = logged
    q = "How many chargebacks did we receive in September?"
    client.post("/api/ask", json={"question": q}, headers=SESSION)
    [a] = read(path)
    assert a["type"] == "answer_returned" and a["status"] == "unanswerable"
    assert a.get("sql") is None and a["row_count"] == 0
