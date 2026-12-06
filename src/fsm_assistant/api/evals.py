"""``GET /api/evals/latest`` — the newest eval run's summary, for the Evals page.

Reads ``evals/results/<run>/summary.json`` written by ``python -m evals.run`` (the eval package
depends on this one, never the other way round, so this only reads the JSON). The directory is
``FSM_EVALS_DIR`` if set (read per request, so tests can point it elsewhere).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from ..config import REPO_ROOT

DEFAULT_RESULTS_DIR = REPO_ROOT / "evals" / "results"
SUMMARY_FILE = "summary.json"  # {run, summary}: written next to results.json by evals.run


def results_dir() -> Path:
    env = os.environ.get("FSM_EVALS_DIR")
    return Path(env) if env else DEFAULT_RESULTS_DIR


def latest_results(root: Path, mode: str | None = None) -> tuple[Path, dict[str, Any]] | None:
    """Newest readable summary under ``root`` of ``mode``; with no mode, the newest live run,
    else the newest of any mode (a later free oracle run must not hide the model comparison)."""
    if mode is None:
        return _latest(root, "live") or _latest(root, None)
    return _latest(root, mode)


def _latest(root: Path, mode: str | None) -> tuple[Path, dict[str, Any]] | None:
    files = sorted(root.glob(f"*/{SUMMARY_FILE}"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            doc = json.loads(path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # a run still being written, or a broken file: try the next one
        if mode is None or doc.get("run", {}).get("mode") == mode:
            return path, doc
    return None


def evals_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/evals/latest")
    def latest(mode: str | None = None) -> dict[str, Any]:
        found = latest_results(results_dir(), mode)
        if found is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "no_eval_results",
                    "reason": "No eval run found. Run `make eval-offline` or `make eval`.",
                },
            )
        path, doc = found
        # No local filesystem paths over HTTP: the database file and the run's output folder.
        run = {k: v for k, v in doc.get("run", {}).items() if k not in ("db_path", "out")}
        return {
            "run_dir": path.parent.name,
            "run": run,
            "summary": doc.get("summary", {}),
        }

    return router
