"""Record the keyless demo set from the real model: ``make record-demo`` (needs a key, ≈ $0.25).

Drives the app's own flows against ``var/fsm.db`` with ``LLMClient`` in record mode, so each
recording's request is byte-identical to what the app sends and replays without a key:

* each Explore starter; each follow-up chip with the starter as history; the other chip after
  it; *Create rule from finding* on the starter and on each follow-up answer;
* the behaviour questions the README lists (a vague question, one the data cannot answer, a
  write request, a median that SQLite has no function for);
* the rule insights the README lists.

Writes ``tests/fixtures/llm_demo/<key>.json`` with ``source: "recorded"``. A recording is a
real answer, so it may not be the one a scripted demo would show (a model may answer a vague
question instead of asking); the script prints each status. Each recording is written as it
arrives, so a run cut short keeps them; re-running replays those and asks only what is missing
(``--fresh`` deletes them first, for a full refresh after a prompt change).

The refusal example (a request for malware) is deliberately not sent to the real API: it stays a
hand-authored recording in ``tests/fixtures/llm/``.
"""

from __future__ import annotations

import argparse
import os
import sys
from itertools import permutations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # repo root

from fsm_assistant.config import REPO_ROOT, Settings  # noqa: E402
from fsm_assistant.context import Context  # noqa: E402
from fsm_assistant.llm import LLMClient  # noqa: E402
from fsm_assistant.nl2sql import AskResult, ContextTurn, ask  # noqa: E402
from fsm_assistant.rules import propose_rule  # noqa: E402

OUT = Settings.from_env().llm_demo_fixtures_dir or HERE / "llm_demo"  # where the app reads
WORKING_DB = REPO_ROOT / "var" / "fsm.db"

# Composer.tsx: the starters, and the chips under an answer (the holdout label is Aug–Oct).
STARTERS = [
    "How many transactions are there of each type?",
    "What is the fraud rate by card brand?",
    "Which merchant categories had the highest fraud rate in Jan–Jul 2019?",
]
CHIPS = ["Does it hold in Aug–Oct?", "Break down by month"]
QUESTIONS = [
    "Show me the suspicious ones",
    "How many chargebacks did we receive in September?",
    "Delete all the refunds",
    "What is the median transaction amount by transaction type?",
    "What's the difference between the discovery and holdout windows? What do they represent?",
]
INSIGHTS = ["Large transactions are risky", "Large chip payments look risky"]


def record(out: Path = OUT, fresh: bool = False) -> int:
    if not WORKING_DB.is_file():
        print(f"{WORKING_DB} not built: run `make setup`.", file=sys.stderr)
        return 2
    settings = Settings.from_env(db_path=WORKING_DB, llm_mode="record", events_path=None)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("No ANTHROPIC_API_KEY: put it in .env.", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    if fresh:  # after a prompt change no old key matches; a failed run: `git checkout` restores
        for old in out.glob("*.json"):
            old.unlink()
    llm = LLMClient(mode="record", fixtures_dir=out, effort=settings.effort, reuse_recordings=True)
    ctx = Context.from_settings(settings, llm)
    spent = 0.0

    def run(question: str, history: list[AskResult]) -> AskResult:
        nonlocal spent
        turns = [ContextTurn(question=h.question, sql=h.sql) for h in history]
        res = ask(ctx, question, history=turns)
        spent += 0 if res.replayed else res.usage.cost_usd
        label = " / ".join([*(h.question for h in history), question])
        print(f"ask   {res.status:20s} {label[:90]}", flush=True)
        return res

    def rule(insight: str, context_sql: str | None = None) -> None:
        nonlocal spent
        prop = propose_rule(ctx, insight, context_sql=context_sql)
        spent += 0 if prop.replayed else prop.usage.cost_usd
        print(f"rule  {prop.status:20s} {prop.where_clause or prop.error or ''}"[:110], flush=True)

    def hand_off(res: AskResult) -> None:  # Create rule from finding (shown when rows came back)
        if res.status == "ok" and res.row_count and res.summary:
            rule(res.summary.strip(), context_sql=res.sql)

    for q in STARTERS:
        start = run(q, [])
        if start.status != "ok":
            continue
        hand_off(start)
        first = {c: run(c, [start]) for c in CHIPS}
        for res in first.values():
            hand_off(res)
        for a, b in permutations(CHIPS, 2):
            if first[a].status == "ok":
                run(b, [start, first[a]])
    for q in QUESTIONS:
        run(q, [])
    for insight in INSIGHTS:
        rule(insight)
    print(f"{len(list(out.glob('*.json')))} recordings in {out}; spent ≈ ${spent:.2f}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--fresh", action="store_true", help="delete the old recordings first")
    return record(fresh=p.parse_args().fresh)


if __name__ == "__main__":
    sys.exit(main())
