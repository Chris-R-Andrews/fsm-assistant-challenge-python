"""All-time model spend on this machine, from the files the app already writes.

The Anthropic API has no endpoint for the prepaid credit balance, and organisation-wide cost
(the Usage and Cost Analytics API) needs an Admin API key, so the app adds up what it knows:

* the usage event log (``FSM_EVENTS_PATH``): every live ``answer_returned`` and
  ``rule_proposed`` carries the call's ``cost_usd`` (replayed answers cost nothing);
* the live eval runs under the results folder: their per-item ``items.jsonl`` (every live
  attempt is appended once, so resumed runs and retried items count in full), or
  ``summary.json`` for a run from before ``items.jsonl`` existed.

Not counted: calls made with the event log off (``make record-demo``, scripts, tests), and an
eval item whose scoring raised (its record carries no cost).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

COSTED_EVENTS = ("answer_returned", "rule_proposed")


@dataclass
class Spend:
    app_usd: float = 0.0
    app_calls: int = 0  # live answers and rule proposals with a cost
    evals_usd: float = 0.0
    eval_runs: int = 0  # live eval runs
    since: str | None = None  # the earliest timestamp counted (ISO 8601)

    @property
    def total_usd(self) -> float:
        return round(self.app_usd + self.evals_usd, 6)


def _json_lines(path: Path) -> Iterator[dict[str, Any]]:
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # a line cut short by a crash
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _cost(value: Any) -> float:
    ok = isinstance(value, int | float) and not isinstance(value, bool) and value == value
    return float(value) if ok and value >= 0 else 0.0


def _earliest(a: str | None, b: Any) -> str | None:
    if not isinstance(b, str) or not b:
        return a
    return b if a is None or b < a else a


def _stamp(run_dir: Path) -> str | None:
    """The start time in a run folder's name (``20261206T091617Z-live``), as ISO 8601."""
    try:
        t = datetime.strptime(run_dir.name.split("-")[0], "%Y%m%dT%H%M%SZ")
    except ValueError:
        return None
    return t.replace(tzinfo=UTC).isoformat()


def _eval_run(run_dir: Path) -> tuple[float, str | None] | None:
    """(cost, started_at) of a live run in ``run_dir``; None for any other mode or folder."""
    ident = _read_json(run_dir / "run.json")
    if ident is not None:  # items.jsonl is ahead of summary.json during and after a resume
        if ident.get("mode") != "live":
            return None
        cost = sum(_cost(r.get("cost_usd")) for r in _json_lines(run_dir / "items.jsonl"))
        return cost, _stamp(run_dir)
    summary = _read_json(run_dir / "summary.json")  # a run from before items.jsonl
    run = (summary or {}).get("run") or {}
    if run.get("mode") != "live":
        return None
    models = ((summary or {}).get("summary") or {}).get("models") or []
    cost = sum(_cost(m.get("cost_total_usd")) for m in models if isinstance(m, dict))
    return cost, run.get("started_at") or _stamp(run_dir)


def all_time(events_path: Path | None, evals_dir: Path | None) -> Spend:
    s = Spend()
    if events_path is not None:
        for e in _json_lines(events_path):
            if e.get("type") not in COSTED_EVENTS or e.get("replayed"):
                continue
            cost = _cost(e.get("cost_usd"))
            if cost:
                s.app_usd += cost
                s.app_calls += 1
                s.since = _earliest(s.since, e.get("ts"))
    if evals_dir is not None and evals_dir.is_dir():
        for run_dir in sorted(p for p in evals_dir.iterdir() if p.is_dir()):
            found = _eval_run(run_dir)
            if found is None:
                continue
            cost, started = found
            s.evals_usd += cost
            s.eval_runs += 1
            s.since = _earliest(s.since, started)
    s.app_usd, s.evals_usd = round(s.app_usd, 6), round(s.evals_usd, 6)
    return s
