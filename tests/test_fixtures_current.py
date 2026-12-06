"""The committed replay fixtures must match what the current prompts would request.

A prompt or schema-description change alters every request hash; without this test the replay
tests would fail with a confusing "no recording". Fix: ``make fixtures`` and commit the result.

The demo set (``fixtures/llm_demo``) is authored on ``var/fsm.db``, which tests never need: its
check rebuilds each recorded request from the current prompts and compares keys, so it runs
without the real database.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fsm_assistant import prompts
from fsm_assistant.config import REPO_ROOT
from fsm_assistant.llm import LLMClient, request_key
from tests.fixtures.author_llm_fixtures import DEMO_OUT, OUT, author
from tests.fixtures.demo_scenarios import DEMO_STARTERS


def test_committed_llm_fixtures_are_current(tmp_path: Path):
    fresh = author(tmp_path / "llm", verbose=False)
    committed = sorted(p.name for p in OUT.glob("*.json"))
    assert fresh == committed, "LLM fixtures are stale: run `make fixtures` and commit them"


def test_demo_fixtures_match_the_current_prompts(ctx):
    # Which prompt and output schema each kind of request uses (keyed by an output field).
    kinds = {
        "sql": (prompts.sql_system_prompt(ctx.schema_text), prompts.SQL_OUTPUT_SCHEMA, None),
        "summary": (prompts.SUMMARY_INSTRUCTIONS, prompts.SUMMARY_OUTPUT_SCHEMA, "low"),
        "where_clause": (
            prompts.rule_system_prompt(ctx.schema_text),
            prompts.RULE_OUTPUT_SCHEMA,
            None,
        ),
    }
    client = LLMClient(mode="replay", fixtures_dir=DEMO_OUT)
    files = sorted(DEMO_OUT.glob("*.json"))
    assert files, "no demo fixtures: run `make fixtures` with var/fsm.db built"
    for path in files:
        doc = json.loads(path.read_text("utf-8"))
        req = doc["request"]
        kind = next(k for k in kinds if k in req["output_config"]["format"]["schema"]["properties"])
        system, schema, effort = kinds[kind]
        rebuilt = client.build_params(
            model=req["model"],
            system=system,
            user=req["messages"][0]["content"],
            schema=schema,
            effort=effort,
        )
        assert request_key(rebuilt) == doc["key"] == path.stem, (
            f"demo fixture {path.name} is stale: run `make fixtures` (needs var/fsm.db)"
        )
        assert doc["source"] == "hand-authored"


def test_demo_summaries_match_the_demo_sql(ctx):
    """Each demo summary was recorded for the SQL the demo replies now produce.

    Starters 1 and 2 reuse SQL replies from ``llm_scenarios.py``, and the shared request keys are
    answered from ``fixtures/llm``. Editing such a reply there changes the SQL the demo runs, so its
    recorded summary (keyed by the rows) never matches again: re-author with var/fsm.db built.
    """
    from fsm_assistant.guard import check_sql

    asks = [
        r for st in DEMO_STARTERS for r in (st.responses, *(f.responses for f in st.follow_ups))
    ]
    expected = {
        check_sql(final["sql"], ctx.schema, max_rows=ctx.settings.max_rows).sql
        for final in ([r for r in replies if "sql" in r][-1] for replies in asks)
    }
    recorded = set()
    for path in DEMO_OUT.glob("*.json"):
        req = json.loads(path.read_text("utf-8"))["request"]
        if "summary" in req["output_config"]["format"]["schema"]["properties"]:
            recorded.add(json.loads(req["messages"][0]["content"])["sql"])
    assert recorded == expected, "demo summaries are stale: run `make fixtures` with var/fsm.db"


def test_demo_covers_the_composer_starters():
    composer = (REPO_ROOT / "frontend/src/components/Composer.tsx").read_text("utf-8")
    block = re.search(r"const STARTERS = \[(.*?)\]", composer, re.S)
    assert block, "STARTERS not found in Composer.tsx"
    starters = re.findall(r"'([^']+)'", block.group(1))
    assert starters == [st.question for st in DEMO_STARTERS]
