"""Write the replay fixtures: ``tests/fixtures/llm/`` (tests) and ``llm_demo/`` (keyless demo).

Run with ``make fixtures``.

Runs every scenario through the real workflow (``nl2sql.ask`` / ``rules.propose_rule``) with
``LLMClient`` in record mode over a ``ScriptedBackend``: the test scenarios (``llm_scenarios.py``)
against a freshly built fixture database, the demo set (``demo_scenarios.py``) against the real
working database ``var/fsm.db``, skipped with a note when it has not been built. Deletes the old
``*.json`` first so stale recordings cannot linger.
"""

from __future__ import annotations

import json
import sys
import tempfile
from itertools import permutations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # repo root, so `tests.fixtures` imports

from fsm_assistant.config import REPO_ROOT, Settings  # noqa: E402
from fsm_assistant.context import Context  # noqa: E402
from fsm_assistant.llm import LLMClient, ScriptedBackend  # noqa: E402
from fsm_assistant.nl2sql import AskResult, ContextTurn, ask  # noqa: E402
from fsm_assistant.rules import propose_rule  # noqa: E402
from tests.fixtures.demo_scenarios import DEMO_STARTERS  # noqa: E402
from tests.fixtures.fixture_db import build_fixture_db  # noqa: E402
from tests.fixtures.llm_scenarios import ASK_SCENARIOS, PROPOSE_SCENARIOS  # noqa: E402

OUT = HERE / "llm"
DEMO_OUT = HERE / "llm_demo"
WORKING_DB = REPO_ROOT / "var" / "fsm.db"


def _client(out: Path, backend: ScriptedBackend, settings: Settings) -> LLMClient:
    return LLMClient(
        mode="record",
        fixtures_dir=out,
        backend=backend,
        effort=settings.effort,
        source_label="hand-authored",
    )


def author(out: Path = OUT, verbose: bool = True) -> list[str]:
    """(Re)write every scenario's fixtures into ``out``; return the file names written."""
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    with tempfile.TemporaryDirectory() as tmp:
        db = build_fixture_db(Path(tmp) / "fixture.db")
        settings = Settings(db_path=db, llm_mode="record", llm_fixtures_dir=out)
        for sc in ASK_SCENARIOS:
            backend = ScriptedBackend(sc.responses)
            ctx = Context.from_settings(settings, _client(out, backend, settings))
            res = ask(
                ctx,
                sc.question,
                history=[ContextTurn(**h) for h in sc.history],
                summarize=sc.summarize,
            )
            assert backend.remaining == 0, f"ask/{sc.name}: {backend.remaining} responses unused"
            if verbose:
                print(f"ask/{sc.name:14s} {res.status:20s} attempts={len(res.attempts)}")
        for sc in PROPOSE_SCENARIOS:
            backend = ScriptedBackend(sc.responses)
            ctx = Context.from_settings(settings, _client(out, backend, settings))
            prop = propose_rule(ctx, sc.insight, context_sql=sc.context_sql)
            assert backend.remaining == 0, f"propose/{sc.name}: {backend.remaining} unused"
            if verbose:
                print(f"propose/{sc.name:10s} {prop.status:20s} attempts={len(prop.attempts)}")
    names = sorted(p.name for p in out.glob("*.json"))
    if verbose:
        print(f"wrote {len(names)} fixtures to {out}")
    return names


def author_demo(
    out: Path = DEMO_OUT, db: Path = WORKING_DB, tests_dir: Path = OUT, verbose: bool = True
) -> list[str] | None:
    """(Re)write the demo fixtures into ``out`` from ``db``; None (nothing written) without it.

    Each starter is asked, then each follow-up chip with the starter as history, then the other
    chip with both as history (the app sends the earlier answers' SQL), then the rule hand-off
    with the starter's summary as the insight. A request whose recording already exists in
    ``tests_dir`` (same key) must have the same response and is not duplicated here.
    """
    if not db.is_file():
        if verbose:
            print(f"demo fixtures skipped: {db} not built (make setup)")
        return None
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        old.unlink()
    settings = Settings(db_path=db, llm_mode="record", llm_fixtures_dir=out)

    def context(responses: list) -> tuple[Context, ScriptedBackend]:
        backend = ScriptedBackend(responses)
        return Context.from_settings(settings, _client(out, backend, settings)), backend

    def run(question: str, responses: list, history: list[ContextTurn]) -> AskResult:
        ctx, backend = context(responses)
        res = ask(ctx, question, history=history)
        label = " / ".join([*(t.question for t in history), question])
        assert res.status == "ok" and res.summary, f"demo {label}: {res.status} {res.error}"
        assert backend.remaining == 0, f"demo {label}: {backend.remaining} responses unused"
        if verbose:
            print(f"demo ask   {label[:70]:70s} rows={res.row_count}")
        return res

    def turn(res: AskResult) -> ContextTurn:
        return ContextTurn(question=res.question, sql=res.sql)

    for st in DEMO_STARTERS:
        start = run(st.question, st.responses, [])
        first = {f.question: run(f.question, f.responses, [turn(start)]) for f in st.follow_ups}
        for a, b in permutations(st.follow_ups, 2):
            run(b.question, b.responses, [turn(start), turn(first[a.question])])
        ctx, backend = context([st.rule])
        prop = propose_rule(ctx, start.summary.strip(), context_sql=start.sql)
        assert prop.status == "ok", f"demo rule {st.question}: {prop.status} {prop.error}"
        assert backend.remaining == 0
        if verbose:
            print(f"demo rule  {prop.where_clause[:70]}")

    for path in out.glob("*.json"):
        twin = tests_dir / path.name
        if twin.is_file():
            same = json.loads(twin.read_text("utf-8"))["response"]
            assert json.loads(path.read_text("utf-8"))["response"] == same, path.name
            path.unlink()
    names = sorted(p.name for p in out.glob("*.json"))
    if verbose:
        print(f"wrote {len(names)} demo fixtures to {out}")
    return names


def main() -> int:
    author()
    author_demo()
    return 0


if __name__ == "__main__":
    sys.exit(main())
