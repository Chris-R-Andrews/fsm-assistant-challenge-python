"""Shared fixtures: a hand-seeded SQLite database and replay-mode settings.

Nothing here touches the network: the LLM client is always in replay mode (or given a
scripted backend), and the database is the small fixture built from ``data/schema.sql``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fsm_assistant.config import Settings
from fsm_assistant.context import Context
from fsm_assistant.llm import LLMClient
from tests.fixtures.fixture_db import build_fixture_db

LLM_FIXTURES = Path(__file__).parent / "fixtures" / "llm"


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_fixture_db(tmp_path_factory.mktemp("db") / "fixture.db")


@pytest.fixture
def settings(fixture_db: Path) -> Settings:
    return Settings(
        db_path=fixture_db,
        llm_mode="replay",
        llm_fixtures_dir=LLM_FIXTURES,
        llm_demo_fixtures_dir=None,  # the demo set is recorded on var/fsm.db; tests never replay it
        allowed_hosts=("testserver",),  # TestClient's Host header
    )


@pytest.fixture
def ctx(settings: Settings) -> Context:
    return Context.from_settings(settings)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any attempt to build a live Anthropic backend in a test is a bug."""

    def boom(self, params):  # pragma: no cover - only runs if a test goes live by mistake
        raise AssertionError("test tried to call the Anthropic API")

    monkeypatch.setattr("fsm_assistant.llm.AnthropicBackend.__call__", boom)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def replay_client(settings: Settings) -> LLMClient:
    return LLMClient(mode="replay", fixtures_dir=settings.llm_fixtures_dir, effort=settings.effort)
