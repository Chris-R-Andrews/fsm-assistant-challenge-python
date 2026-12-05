"""HTTP contract via FastAPI's TestClient, replay mode, fixture database."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from fsm_assistant.api import create_app
from tests.fixtures.llm_scenarios import ASK_SCENARIOS, PROPOSE_SCENARIOS


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


def test_health(client, settings):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["db_ok"] and body["llm_mode"] == "replay"


def test_health_degraded_without_database(settings, tmp_path):
    from dataclasses import replace

    c = TestClient(create_app(replace(settings, db_path=tmp_path / "missing.db")))
    body = c.get("/api/health").json()
    assert body["status"] == "degraded" and not body["db_ok"] and "make setup" in body["db_error"]


def test_schema(client):
    body = client.get("/api/schema").json()
    names = [t["name"] for t in body["tables"]]
    assert names[0] == "transactions" and "fraud_labels" in names
    assert body["windows"]["holdout"] == {"start": "2019-08-01", "end_exclusive": "2019-11-01"}


def test_models(client):
    body = client.get("/api/models").json()
    assert body["default"] == "claude-sonnet-5-5"
    ids = [m["id"] for m in body["models"]]
    assert ids == ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


def test_ask_ok(client):
    sc = ASK_SCENARIOS[0]
    r = client.post("/api/ask", json={"question": sc.question})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["row_count"] == 3
    assert body["usage"]["calls"] == 2
    assert body["attempts"][0]["error"] is None


def test_ask_clarification(client):
    r = client.post("/api/ask", json={"question": "Show me the suspicious ones"})
    assert r.json()["status"] == "needs_clarification"


def test_ask_unknown_model_is_400(client):
    r = client.post("/api/ask", json={"question": "x", "model": "gpt-4"})
    assert r.status_code == 400
    assert r.json()["detail"]["error"] == "unknown_model"


def test_ask_unrecorded_question_is_404_in_replay(client):
    r = client.post("/api/ask", json={"question": "never recorded"})
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "no_recording"
    reason = r.json()["detail"]["reason"]
    assert "/" not in reason and ".json" not in reason  # no filesystem path
    assert "key " not in reason.replace("API key", "")  # no internal request key


def test_ask_validation(client):
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_query_runs_guarded_sql(client):
    r = client.post("/api/query", json={"sql": "SELECT COUNT(*) AS n FROM transactions"})
    assert r.status_code == 200
    assert r.json()["rows"] == [[26]] and r.json()["limit_added"]


def test_query_rejects_writes(client):
    r = client.post("/api/query", json={"sql": "DELETE FROM transactions"})
    assert r.status_code == 400
    assert r.json()["detail"]["error"] == "guard_rejected"


def test_rules_evaluate(client):
    r = client.post("/api/rules/evaluate", json={"where_clause": "amount_usd_cents > 50000"})
    assert r.status_code == 200
    windows = {w["name"]: w for w in r.json()["windows"]}
    assert windows["discovery"]["fraud_caught"] == 4
    assert windows["holdout"]["alerts"] == 4


def test_rules_evaluate_invalid(client):
    r = client.post("/api/rules/evaluate", json={"where_clause": "is_fraud = 1"})
    assert r.status_code == 400
    assert r.json()["detail"]["error"] == "invalid_rule"


def test_rules_propose(client):
    sc = PROPOSE_SCENARIOS[0]
    r = client.post("/api/rules/propose", json={"insight": sc.insight})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["evaluation"]["windows"][1]["name"] == "holdout"


def test_cors_allows_vite_dev_server(client):
    r = client.options(
        "/api/ask",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
