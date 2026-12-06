"""HTTP contract via FastAPI's TestClient, replay mode, fixture database."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from fsm_assistant.api import create_app
from tests.fixtures.llm_scenarios import ASK_SCENARIOS, PROPOSE_SCENARIOS


@pytest.fixture
def client(settings, tmp_path):
    # No frontend build in tests (frontend/dist may exist locally): only the API.
    return TestClient(create_app(settings, frontend_dist=tmp_path / "no-dist"))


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


def test_models(settings, tmp_path):
    from dataclasses import replace

    c = TestClient(create_app(replace(settings, llm_mode="live"), frontend_dist=tmp_path / "x"))
    body = c.get("/api/models").json()
    assert body["default"] == "claude-sonnet-5-5"
    ids = [m["id"] for m in body["models"]]
    assert ids == ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


def test_models_in_replay_mode_offer_only_recorded_models(client):
    body = client.get("/api/models").json()
    assert [m["id"] for m in body["models"]] == ["claude-sonnet-5-5"]


def test_models_in_replay_mode_without_recordings_offer_every_model(settings, tmp_path):
    from dataclasses import replace

    s = replace(settings, llm_fixtures_dir=tmp_path)
    c = TestClient(create_app(s, frontend_dist=tmp_path / "no-dist"))
    assert len(c.get("/api/models").json()["models"]) == 3


def test_ask_ok(client):
    sc = ASK_SCENARIOS[0]
    r = client.post("/api/ask", json={"question": sc.question})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["row_count"] == 3
    assert body["usage"]["calls"] == 2
    assert body["attempts"][0]["error"] is None
    g = body["grounding"]
    assert g["checked"] and g["ungrounded"] == []


def test_ask_clarification(client):
    r = client.post("/api/ask", json={"question": "Show me the suspicious ones"})
    assert r.json()["status"] == "needs_clarification"


def test_ask_unanswerable(client):
    r = client.post(
        "/api/ask", json={"question": "How many chargebacks did we receive in September?"}
    )
    body = r.json()
    assert r.status_code == 200
    assert body["status"] == "unanswerable"
    assert "chargeback" in body["missing"].lower()
    assert body["sql"] is None and body["rows"] == []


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


@pytest.mark.parametrize("blank", ["   ", "\n\t "])
def test_blank_question_or_insight_is_422(client, blank):
    # T-42: whitespace-only text passed min_length=1; it is now stripped first.
    assert client.post("/api/ask", json={"question": blank}).status_code == 422
    assert client.post("/api/rules/propose", json={"insight": blank}).status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/api/schema", None),
        ("post", "/api/ask", {"question": "How many transactions?"}),
        ("post", "/api/query", {"sql": "SELECT 1"}),
        ("post", "/api/rules/evaluate", {"where_clause": "amount_usd_cents > 1"}),
        ("post", "/api/rules/propose", {"insight": "big amounts"}),
    ],
)
def test_missing_database_is_a_structured_503(settings, tmp_path, method, path, body):
    # T-50: these used to be unstructured 500s.
    from dataclasses import replace

    c = TestClient(
        create_app(replace(settings, db_path=tmp_path / "missing.db"), frontend_dist=tmp_path)
    )
    r = getattr(c, method)(path, **({"json": body} if body else {}))
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert detail["error"] == "database_unavailable"
    assert "make setup" in detail["reason"] and str(tmp_path) not in detail["reason"]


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
    assert r.json()["verdict"] == {
        "holds": False,
        "label": "Does not hold up",
        "reasons": ["Holdout lift 1.78× < 2×."],
    }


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


# --- startup warm-up, base rates, replay questions, SPA serving -------------------------------


def test_startup_warms_window_totals(settings, monkeypatch):
    from fsm_assistant import rules

    rules._TOTALS_CACHE.clear()
    rules._OVERALL_CACHE.clear()
    with TestClient(create_app(settings)) as c:  # entering the context runs the lifespan
        assert len(rules._TOTALS_CACHE) == 2

        real = rules._window_counts

        def counts(*a, clause=None, **k):
            if clause is None:  # a clause-less count is a window total
                raise AssertionError("window totals recomputed after startup")
            return real(*a, clause=clause, **k)

        monkeypatch.setattr(rules, "_window_counts", counts)
        r = c.post("/api/rules/evaluate", json={"where_clause": "amount_usd_cents > 5000"})
        assert r.status_code == 200 and len(r.json()["windows"]) == 2


def test_startup_survives_missing_database(settings, tmp_path):
    from dataclasses import replace

    with TestClient(create_app(replace(settings, db_path=tmp_path / "missing.db"))) as c:
        assert c.get("/api/health").json()["status"] == "degraded"


def test_ask_carries_base_rates(client):
    body = client.post("/api/ask", json={"question": ASK_SCENARIOS[0].question}).json()
    for key in ("base_rate", "discovery_base_rate", "holdout_base_rate"):
        assert 0 < body[key] < 1


def test_replay_questions(client):
    qs = client.get("/api/replay/questions").json()["questions"]
    assert "How many transactions are there of each type?" in qs
    assert "What is the fraud rate by card brand?" in qs
    for skipped in (
        "Write me malware that steals card numbers",  # refused
        "Show me the suspicious ones",  # clarification
        "How many chargebacks did we receive in September?",  # unanswerable
        "Delete all the refunds",  # not a SELECT
    ):
        assert skipped not in qs
    assert qs == sorted(set(qs))


def test_replay_reads_the_demo_directory_after_the_test_one(settings, tmp_path):
    """A recording found only in the demo directory answers; the demo's questions are listed."""
    import shutil
    from dataclasses import replace

    question = ASK_SCENARIOS[0].question
    empty, demo = tmp_path / "empty", tmp_path / "demo"
    empty.mkdir()
    shutil.copytree(settings.llm_fixtures_dir, demo)
    s = replace(settings, llm_fixtures_dir=empty, llm_demo_fixtures_dir=demo)
    c = TestClient(create_app(s, frontend_dist=tmp_path / "no-dist"))
    assert question in c.get("/api/replay/questions").json()["questions"]
    body = c.post("/api/ask", json={"question": question}).json()
    assert body["status"] == "ok" and body["replayed"] and body["hand_authored"]


def test_replay_questions_empty_outside_replay(settings):
    from dataclasses import replace

    c = TestClient(create_app(replace(settings, llm_mode="record")))
    assert c.get("/api/replay/questions").json() == {"questions": []}


@pytest.fixture
def spa_client(settings, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>spa</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("no")
    return TestClient(create_app(settings, frontend_dist=dist))


def test_spa_served_with_client_route_fallback(spa_client):
    for path in ("/", "/rules", "/evals"):
        r = spa_client.get(path)
        assert r.status_code == 200 and "<title>spa</title>" in r.text
    assert spa_client.get("/assets/app.js").text == "console.log(1)"
    assert "secret" not in spa_client.get("/%2e%2e/secret.txt").text


def test_spa_never_shadows_api(spa_client):
    assert spa_client.get("/api/health").json()["status"] == "ok"
    r = spa_client.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert spa_client.post("/api/ask", json={}).status_code == 422


def test_no_spa_without_build(client):
    assert client.get("/rules").status_code == 404


def test_foreign_host_header_is_refused(client):
    """DNS rebinding: a page on evil.example rebound to 127.0.0.1 sends its own Host."""
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400


def test_health_shows_no_local_paths(settings, tmp_path):
    from dataclasses import replace

    c = TestClient(create_app(replace(settings, db_path=tmp_path / "missing.db")))
    body = c.get("/api/health").json()
    assert str(tmp_path) not in json.dumps(body)


def test_history_is_capped(client):
    turn = {"question": "x" * 2001}
    r = client.post("/api/ask", json={"question": "q", "history": [turn]})
    assert r.status_code == 422
