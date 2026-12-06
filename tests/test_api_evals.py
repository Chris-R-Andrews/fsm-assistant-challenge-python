"""``GET /api/evals/latest``: newest run summary, 404 when there is none."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fsm_assistant.api import create_app


@pytest.fixture
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "results"
    root.mkdir()
    monkeypatch.setenv("FSM_EVALS_DIR", str(root))
    return root


@pytest.fixture
def client(settings, tmp_path):
    return TestClient(create_app(settings, frontend_dist=tmp_path / "no-dist"))


def _write(root: Path, name: str, mode: str, mtime: float) -> None:
    d = root / name
    d.mkdir()
    doc = {
        "run": {
            "mode": mode,
            "label": f"{mode} run",
            "db_path": "/home/someone/var/fsm.db",
            "out": "/home/someone/evals/results/x",
        },
        "summary": {"models": [{"model": mode}]},
        "items": [{"id": "big list, not returned"}],
    }
    p = d / "summary.json"
    p.write_text(json.dumps(doc))
    os.utime(p, (mtime, mtime))


def test_latest_is_404_without_runs(client, results):
    r = client.get("/api/evals/latest")
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "no_eval_results"


def test_latest_returns_newest_summary_without_items(client, results):
    _write(results, "20261201T000000Z-live", "live", 1_000)
    _write(results, "20261205T000000Z-oracle", "oracle", 2_000)
    (results / "broken").mkdir()
    (results / "broken" / "summary.json").write_text("{not json")
    os.utime(results / "broken" / "summary.json", (3_000, 3_000))

    # With no mode, the newest live run wins over a later (free) oracle run.
    body = client.get("/api/evals/latest").json()
    assert body["run_dir"] == "20261201T000000Z-live"
    assert body["summary"]["models"] == [{"model": "live"}]
    oracle = client.get("/api/evals/latest", params={"mode": "oracle"}).json()
    assert oracle["run_dir"] == "20261205T000000Z-oracle"
    assert "items" not in body
    assert "db_path" not in body["run"] and "out" not in body["run"]  # no local paths

    live = client.get("/api/evals/latest", params={"mode": "live"}).json()
    assert live["run_dir"] == "20261201T000000Z-live"


def test_latest_falls_back_to_any_mode_without_a_live_run(client, results):
    _write(results, "20261205T000000Z-oracle", "oracle", 2_000)
    assert client.get("/api/evals/latest").json()["run"]["mode"] == "oracle"


def test_spend_adds_live_eval_runs_and_has_no_paths(client, results):
    d = results / "r-live"
    d.mkdir()
    doc = {
        "run": {"mode": "live", "started_at": "2026-12-06T09:16:17+00:00", "out": "/home/x"},
        "summary": {"models": [{"cost_total_usd": 0.4}, {"cost_total_usd": 0.29}]},
    }
    (d / "summary.json").write_text(json.dumps(doc))
    body = client.get("/api/spend").json()
    assert body["evals_usd"] == pytest.approx(0.69) and body["eval_runs"] == 1
    assert body["total_usd"] == pytest.approx(body["app_usd"] + 0.69)
    assert body["since"] == "2026-12-06T09:16:17+00:00"
    assert set(body) == {"total_usd", "app_usd", "app_calls", "evals_usd", "eval_runs", "since"}
