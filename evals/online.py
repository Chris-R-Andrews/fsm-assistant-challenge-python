"""Online metrics from the usage event log: ``uv run python -m evals.online [--events PATH]``.

Reads ``var/events.jsonl`` (written by the API, see ``fsm_assistant.events``), prints a Markdown
report and writes it to ``--out`` (default ``var/online-report.md``). With no events it prints one
line and exits 0. Definitions are in evals/agent-guide.md ("Online metrics").
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

from fsm_assistant.config import REPO_ROOT
from fsm_assistant.events import EVENT_FIELDS, type_ok

DEFAULT_EVENTS = REPO_ROOT / "var" / "events.jsonl"
DEFAULT_OUT = REPO_ROOT / "var" / "online-report.md"
# "unanswerable" is the answer status added by T-56; until it exists its rate reads 0%.
RATE_STATUSES = ("needs_clarification", "unanswerable", "refused", "failed", "error")
NO_SESSION = "(no session)"


def _clean(e: Any) -> dict[str, Any]:
    """Validate one parsed line against the event whitelist; raise ValueError if it is bad.

    ``ts`` becomes an aware UTC datetime. Anything that would crash ``compute`` is rejected here.
    """
    if not isinstance(e, dict) or e.get("type") not in EVENT_FIELDS:
        raise ValueError("type")
    sid = e.get("session_id")
    if sid is not None and not isinstance(sid, str):
        raise ValueError("session_id")
    for k, kind in EVENT_FIELDS[e["type"]].items():
        if k in e and not type_ok(e[k], kind):
            raise ValueError(k)
    ts = datetime.fromisoformat(e["ts"])  # KeyError / TypeError / ValueError -> bad line
    return {**e, "ts": ts if ts.tzinfo else ts.replace(tzinfo=UTC)}


def load_events(path: Path) -> tuple[list[dict[str, Any]], int]:
    """The events, plus how many lines were skipped as unreadable."""
    events, bad = [], 0
    # Split on "\n" only: the writer escapes everything else (str.splitlines also splits on
    # U+2028 and friends).
    for line in path.read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        try:
            events.append(_clean(json.loads(line)))
        except (ValueError, KeyError, TypeError):
            bad += 1
    return events, bad


def drop_replay(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Without replayed events, or the other events of a session that contains one."""
    replay_sessions = {
        e.get("session_id") for e in events if e.get("replayed") and e.get("session_id")
    }
    return [
        e for e in events if not e.get("replayed") and e.get("session_id") not in replay_sessions
    ]


def _rate(num: int, den: int) -> float | None:
    return num / den if den else None


def _pct(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.0f}%"


def _sid(e: dict[str, Any]) -> str:
    return e.get("session_id") or NO_SESSION


def _clause(e: dict[str, Any]) -> tuple[str, str]:
    return _sid(e), " ".join(e.get("where_clause", "").split())


def _first_per_session(events: list[dict[str, Any]]) -> dict[str, datetime]:
    first: dict[str, datetime] = {}
    for e in events:
        first[_sid(e)] = min(e["ts"], first.get(_sid(e), e["ts"]))
    return first


def compute(events: list[dict[str, Any]]) -> dict[str, Any]:
    """All the metrics as plain data (the report is just a rendering of this)."""
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in events:
        by_type[e["type"]].append(e)
    answers, proposals = by_type["answer_returned"], by_type["rule_proposed"]

    # SQL edit rate: distinct answers (session + SQL) on both sides; an answer edited twice, or
    # asked twice, counts once. Answers without SQL (clarification, refusal, error) cannot be
    # edited and count per event.
    edited = {(_sid(e), e.get("from_sql")) for e in by_type["sql_edited"]}
    status_of = {
        (_sid(a), a["sql"]): a["status"] for a in answers if a.get("sql") and "status" in a
    }
    per_status: dict[str, dict[str, int]] = {}
    for status in status_of.values():
        per_status.setdefault(status, {"answers": 0, "edited": 0})["answers"] += 1
    for a in answers:
        if not a.get("sql"):
            per_status.setdefault(a.get("status", "?"), {"answers": 0, "edited": 0})["answers"] += 1
    for key in edited & status_of.keys():
        per_status[status_of[key]]["edited"] += 1
    ok = per_status.get("ok", {"answers": 0, "edited": 0})

    # Rule acceptance: distinct (session, clause) saved that an ok proposal in the same session
    # produced, over distinct ok proposals. Saves with no matching proposal are counted apart.
    proposed = {_clause(p) for p in proposals if p.get("status") == "ok" and p.get("where_clause")}
    saved = {_clause(e) for e in by_type["rule_saved"]}
    accepted = saved & proposed

    # Time to first saved rule: from the session's first answer (its first question) to its first
    # save; sessions that saved without asking anything are left out.
    started, first_save = _first_per_session(answers), _first_per_session(by_type["rule_saved"])
    to_first = [(first_save[s] - started[s]).total_seconds() for s in first_save if s in started]

    cost: dict[str, float] = defaultdict(float)
    for e in answers + proposals:
        cost[_sid(e)] += e.get("cost_usd", 0.0)
    latencies = [a["latency_ms"] for a in answers if "latency_ms" in a]
    statuses = Counter(a.get("status") for a in answers)

    return {
        "events": len(events),
        "sessions": len({_sid(e) for e in events}),
        "answers": len(answers),
        "proposals": len(proposals),
        "proposals_ok": len(proposed),
        "rules_saved": len(saved),
        "rules_accepted": len(accepted),
        "rules_saved_without_proposal": len(saved - proposed),
        "rule_acceptance": _rate(len(accepted), len(proposed)),
        "sql_edit_rate": _rate(ok["edited"], ok["answers"]),
        "sql_edit_by_status": {
            s: {**v, "rate": _rate(v["edited"], v["answers"])}
            for s, v in sorted(per_status.items())
        },
        "sessions_with_saved_rule": len(to_first),
        "median_seconds_to_first_saved_rule": median(to_first) if to_first else None,
        "status_rates": {s: _rate(statuses[s], len(answers)) for s in RATE_STATUSES},
        # Errors (model or DB unreachable) never reached the repair loop: not in the denominator.
        "repair_rate": _rate(
            sum(1 for a in answers if a.get("repairs", 0) > 0),
            sum(1 for a in answers if a.get("status") != "error"),
        ),
        "median_latency_ms": median(latencies) if latencies else None,
        "median_cost_per_session_usd": median(cost.values()) if cost else None,
        "total_cost_usd": sum(cost.values()),
    }


def _dur(seconds: float | None) -> str:
    if seconds is None:
        return "–"
    return f"{seconds:.0f} s" if seconds < 120 else f"{seconds / 60:.1f} min"


def render(m: dict[str, Any], bad_lines: int = 0, replay_note: str = "") -> str:
    cost = m["median_cost_per_session_usd"]
    lat = m["median_latency_ms"]
    lines = [
        "# Online metrics",
        "",
        f"{m['events']} events from {m['sessions']} sessions: {m['answers']} answers, "
        f"{m['proposals']} rule proposals, {m['rules_saved']} rules saved."
        + (f" {bad_lines} unreadable lines skipped." if bad_lines else "")
        + replay_note,
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Rule acceptance (proposed rules saved / ok proposals) | {_pct(m['rule_acceptance'])} "
        f"({m['rules_accepted']} / {m['proposals_ok']}) |",
        f"| Rules saved without a proposal (hand-written or edited) | "
        f"{m['rules_saved_without_proposal']} |",
        f"| SQL edit rate (edited / ok answers) | {_pct(m['sql_edit_rate'])} |",
        f"| Median time to first saved rule | {_dur(m['median_seconds_to_first_saved_rule'])} "
        f"({m['sessions_with_saved_rule']} of {m['sessions']} sessions saved one) |",
        *(
            f"| {s.replace('_', ' ').capitalize()} rate | {_pct(r)} |"
            for s, r in m["status_rates"].items()
        ),
        f"| Repair rate (answers needing a repair) | {_pct(m['repair_rate'])} |",
        f"| Median answer latency | {'–' if lat is None else f'{lat / 1000:.1f} s'} |",
        f"| Median cost per session | {'–' if cost is None else f'${cost:.4f}'} "
        f"(total ${m['total_cost_usd']:.4f}) |",
        "",
        "## SQL edit rate by answer status",
        "",
        "| Status | Answers | Edited | Rate |",
        "|---|---|---|---|",
        *(
            f"| {s} | {v['answers']} | {v['edited']} | {_pct(v['rate'])} |"
            for s, v in m["sql_edit_by_status"].items()
        ),
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.online", description=__doc__.split("\n\n")[0])
    p.add_argument("--events", type=Path, default=DEFAULT_EVENTS, help="the JSON-lines event log")
    p.add_argument(
        "--include-replay", action="store_true", help="keep replayed (recorded-demo) sessions"
    )
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write the report")
    args = p.parse_args(argv)

    events, bad = load_events(args.events) if args.events.is_file() else ([], 0)
    if not events:
        print(f"No events in {args.events} yet: use the app (with FSM_EVENTS_PATH set) first.")
        return 0
    note = ""
    if not args.include_replay:
        kept = drop_replay(events)
        if len(kept) < len(events):
            note = f" {len(events) - len(kept)} replayed events excluded (--include-replay)."
        events = kept
        if not events:
            print(f"Only replayed events in {args.events}; pass --include-replay to include them.")
            return 0
    report = render(compute(events), bad, note)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(report)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
