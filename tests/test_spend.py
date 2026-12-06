"""All-time spend from the event log and the live eval runs (``fsm_assistant.spend``)."""

from __future__ import annotations

import json
from pathlib import Path

from fsm_assistant.spend import all_time


def _lines(path: Path, rows: list) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + "{cut short", "utf-8")


def _run(root: Path, name: str, mode: str, summary: bool, costs: list[float]) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "run.json").write_text(json.dumps({"mode": mode}), "utf-8")
    _lines(d / "items.jsonl", [{"cost_usd": c} for c in costs])
    if summary:
        doc = {
            "run": {"mode": mode, "started_at": "2026-12-06T09:16:17+00:00"},
            "summary": {"models": [{"cost_total_usd": sum(costs)}]},
        }
        (d / "summary.json").write_text(json.dumps(doc), "utf-8")


def test_adds_live_answers_rules_and_live_eval_runs(tmp_path: Path):
    events = tmp_path / "events.jsonl"
    _lines(
        events,
        [
            {"ts": "2026-12-06T10:00:00", "type": "answer_returned", "cost_usd": 0.01},
            {"ts": "2026-12-06T08:00:00", "type": "rule_proposed", "cost_usd": 0.02},
            {
                "ts": "2026-12-05T08:00:00",
                "type": "answer_returned",
                "cost_usd": 9,
                "replayed": True,
            },
            {"ts": "2026-12-05T08:00:00", "type": "rule_evaluated", "cost_usd": 9},
            {"type": "answer_returned", "status": "error"},  # no cost
            {"type": "answer_returned", "cost_usd": "1"},  # not a number
        ],
    )
    evals = tmp_path / "results"
    _run(evals, "a-live", "live", summary=True, costs=[0.5, 0.25])
    _run(evals, "b-live", "live", summary=False, costs=[0.1])  # cut short: items only
    _run(evals, "c-oracle", "oracle", summary=True, costs=[7.0])
    (evals / "stray.txt").write_text("x")

    s = all_time(events, evals)
    assert (s.app_usd, s.app_calls) == (0.03, 2)
    assert (s.evals_usd, s.eval_runs) == (0.85, 2)
    assert s.total_usd == 0.88
    assert s.since == "2026-12-06T08:00:00"


def test_missing_files_mean_nothing_spent(tmp_path: Path):
    s = all_time(tmp_path / "none.jsonl", tmp_path / "none")
    assert (s.total_usd, s.app_calls, s.eval_runs, s.since) == (0.0, 0, 0, None)
    assert all_time(None, None).total_usd == 0.0


def test_items_win_over_a_lagging_summary_and_old_runs_use_the_summary(tmp_path: Path):
    evals = tmp_path / "results"
    # A resumed run: items.jsonl has the first attempt and the retry; summary.json only the retry.
    _run(evals, "20261207T100000Z-live", "live", summary=True, costs=[0.2])
    with (evals / "20261207T100000Z-live" / "items.jsonl").open("a") as f:
        f.write('\n{"cost_usd": 0.3}\n')
    # A run from before items.jsonl and run.json existed.
    old = evals / "20261206T091617Z-live"
    old.mkdir()
    doc = {"run": {"mode": "live"}, "summary": {"models": [{"cost_total_usd": 0.69}]}}
    (old / "summary.json").write_text(json.dumps(doc), "utf-8")
    s = all_time(None, evals)
    assert (round(s.evals_usd, 6), s.eval_runs) == (1.19, 2)
    assert s.since == "2026-12-06T09:16:17+00:00"  # from the folder name
