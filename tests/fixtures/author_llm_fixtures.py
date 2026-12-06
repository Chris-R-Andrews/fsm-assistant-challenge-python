"""Write the test replay fixtures ``tests/fixtures/llm/`` (hand-authored, scripted scenarios).

Run with ``make fixtures``.

Runs every scenario through the real workflow (``nl2sql.ask`` / ``rules.propose_rule``) with
``LLMClient`` in record mode over a ``ScriptedBackend``: the test scenarios (``llm_scenarios.py``)
against a freshly built fixture database. Deletes the old ``*.json`` first so stale recordings
cannot linger. The keyless demo set is recorded from the real model instead: ``record_demo.py``.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # repo root, so `tests.fixtures` imports

from fsm_assistant.config import Settings  # noqa: E402
from fsm_assistant.context import Context  # noqa: E402
from fsm_assistant.llm import LLMClient, ScriptedBackend  # noqa: E402
from fsm_assistant.nl2sql import ContextTurn, ask  # noqa: E402
from fsm_assistant.rules import propose_rule  # noqa: E402
from tests.fixtures.fixture_db import build_fixture_db  # noqa: E402
from tests.fixtures.llm_scenarios import ASK_SCENARIOS, PROPOSE_SCENARIOS  # noqa: E402

OUT = HERE / "llm"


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


def main() -> int:
    author()
    return 0


if __name__ == "__main__":
    sys.exit(main())
