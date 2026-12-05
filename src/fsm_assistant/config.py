"""Settings from the environment (and a git-ignored ``.env`` at the repo root).

Every knob has a safe default so tests can build a ``Settings`` directly without touching the
environment. ``Settings.from_env()`` is what the API and CLI use.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_MODEL = "claude-sonnet-5-5"
LLM_MODES = ("live", "replay", "record")
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


def _load_dotenv() -> None:
    """Load ``.env`` from the repo root if python-dotenv is available; never override real env."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dotenv ships with uvicorn[standard]
        return
    load_dotenv(REPO_ROOT / ".env", override=False)


def _resolve(path: str | os.PathLike[str]) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (REPO_ROOT / p)


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: REPO_ROOT / "var" / "fsm.db")
    model: str = DEFAULT_MODEL
    llm_mode: str = "live"
    llm_fixtures_dir: Path = field(default_factory=lambda: REPO_ROOT / "tests" / "fixtures" / "llm")
    effort: str = "medium"
    max_rows: int = 1000  # rows returned to the caller (forced LIMIT and fetch cap)
    query_timeout_s: float = 10.0  # wall-clock cap for one generated query
    rule_timeout_s: float = 60.0  # wall-clock cap for one rule-scoring query
    max_repairs: int = 2  # repair attempts after the first generation
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    def __post_init__(self) -> None:
        if self.llm_mode not in LLM_MODES:
            raise ValueError(f"FSM_LLM_MODE must be one of {LLM_MODES}, got {self.llm_mode!r}")
        if self.effort not in EFFORT_LEVELS:
            raise ValueError(f"FSM_EFFORT must be one of {EFFORT_LEVELS}, got {self.effort!r}")

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        _load_dotenv()
        env = os.environ
        s = cls(
            db_path=_resolve(env.get("FSM_DB_PATH", "var/fsm.db")),
            model=env.get("FSM_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL,
            llm_mode=env.get("FSM_LLM_MODE", "live") or "live",
            llm_fixtures_dir=_resolve(env.get("FSM_LLM_FIXTURES", "tests/fixtures/llm")),
            effort=env.get("FSM_EFFORT", "medium") or "medium",
            max_rows=int(env.get("FSM_MAX_ROWS", "1000")),
            query_timeout_s=float(env.get("FSM_QUERY_TIMEOUT_S", "10")),
            rule_timeout_s=float(env.get("FSM_RULE_TIMEOUT_S", "60")),
            max_repairs=int(env.get("FSM_MAX_REPAIRS", "2")),
        )
        return replace(s, **overrides) if overrides else s  # type: ignore[arg-type]
