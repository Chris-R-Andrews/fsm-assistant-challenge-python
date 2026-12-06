"""The committed replay fixtures must match what the current prompts would request.

A prompt or schema-description change alters every request hash; without this test the replay
tests would fail with a confusing "no recording". Fix: ``make fixtures`` and commit the result.

The demo set (``fixtures/llm_demo``) is recorded from the real model on ``var/fsm.db``
(``make record-demo``): its check rebuilds each recorded request from the current prompts and
compares keys, so it runs without the real database or a key. Fix: ``make record-demo
ARGS=--fresh`` (needs a key, about $0.25).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fsm_assistant import prompts
from fsm_assistant.config import REPO_ROOT
from fsm_assistant.llm import LLMClient, request_key
from tests.fixtures.author_llm_fixtures import OUT, author
from tests.fixtures.record_demo import OUT as DEMO_OUT
from tests.fixtures.record_demo import STARTERS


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
    assert files, "no demo fixtures: run `make record-demo` (needs a key)"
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
            f"demo fixture {path.name} is stale: run `make record-demo ARGS=--fresh`"
        )
        assert doc["source"] == "recorded"


def test_demo_covers_the_composer_starters():
    composer = (REPO_ROOT / "frontend/src/components/Composer.tsx").read_text("utf-8")
    block = re.search(r"const STARTERS = \[(.*?)\]", composer, re.S)
    assert block, "STARTERS not found in Composer.tsx"
    starters = re.findall(r"'([^']+)'", block.group(1))
    assert starters == STARTERS
