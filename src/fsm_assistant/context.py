"""The one object the workflows need: settings, the loaded schema, and an LLM client."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from functools import cached_property

from .config import Settings
from .db import connect_ro
from .llm import LLMClient
from .schema import Schema, describe_for_prompt, load_schema


@dataclass
class Context:
    settings: Settings
    llm: LLMClient

    @classmethod
    def from_settings(cls, settings: Settings, llm: LLMClient | None = None) -> Context:
        if llm is None:
            llm = LLMClient(
                mode=settings.llm_mode,
                # Replay reads the demo set first; record mode writes to the test set, never
                # into the curated demo set (that is `make record-demo`'s job).
                fixtures_dir=(
                    settings.replay_dirs[0]
                    if settings.llm_mode == "replay"
                    else settings.llm_fixtures_dir
                ),
                effort=settings.effort,
                timeout_s=settings.llm_timeout_s,
                extra_fixtures_dirs=settings.replay_dirs[1:]
                if settings.llm_mode == "replay"
                else (),
            )
        return cls(settings=settings, llm=llm)

    def connect(self) -> sqlite3.Connection:
        """A fresh read-only connection (one per request; cheap, and thread-safe that way)."""
        return connect_ro(self.settings.db_path)

    @cached_property
    def schema(self) -> Schema:
        with closing(self.connect()) as conn:
            return load_schema(conn)

    @cached_property
    def schema_text(self) -> str:
        return describe_for_prompt(self.schema)
