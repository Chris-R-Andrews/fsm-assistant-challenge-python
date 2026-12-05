"""The committed replay fixtures must match what the current prompts would request.

A prompt or schema-description change alters every request hash; without this test the replay
tests would fail with a confusing "no recording". Fix: ``make fixtures`` and commit the result.
"""

from __future__ import annotations

from pathlib import Path

from tests.fixtures.author_llm_fixtures import OUT, author


def test_committed_llm_fixtures_are_current(tmp_path: Path):
    fresh = author(tmp_path / "llm", verbose=False)
    committed = sorted(p.name for p in OUT.glob("*.json"))
    assert fresh == committed, "LLM fixtures are stale: run `make fixtures` and commit them"
