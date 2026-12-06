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


def _env_number(name: str, default: str, kind: type[int] | type[float]) -> int | float:
    raw = os.environ.get(name, default)
    try:
        return kind(raw)
    except ValueError:
        what = "an integer" if kind is int else "a number"
        raise ValueError(f"{name} must be {what}, got {raw!r}") from None


def _resolve(path: str | os.PathLike[str]) -> Path:
    p = Path(path)
    return p if p.is_absolute() else (REPO_ROOT / p)


def _events_path(raw: str) -> Path | None:
    return _resolve(raw) if raw.strip() else None


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: REPO_ROOT / "var" / "fsm.db")
    model: str = DEFAULT_MODEL
    llm_mode: str = "live"
    llm_fixtures_dir: Path = field(default_factory=lambda: REPO_ROOT / "tests" / "fixtures" / "llm")
    # Replay also reads the keyless-demo recordings (authored against var/fsm.db); None: off.
    llm_demo_fixtures_dir: Path | None = field(
        default_factory=lambda: REPO_ROOT / "tests" / "fixtures" / "llm_demo"
    )
    effort: str = "medium"
    max_rows: int = 1000  # rows returned to the caller (forced LIMIT and fetch cap)
    query_timeout_s: float = 10.0  # wall-clock cap for one generated query
    rule_timeout_s: float = 60.0  # wall-clock cap for one rule-scoring query
    llm_timeout_s: float = 120.0  # one model request (the SDK retries once); bounds /api/ask
    max_repairs: int = 2  # repair attempts after the first generation
    events_path: Path | None = None  # usage event log (JSON lines); None = logging off
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    # Host headers the API answers (DNS-rebinding guard: a web page that rebinds its own domain
    # to 127.0.0.1 sends its own Host and is refused). Tests add TestClient's "testserver".
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "[::1]")

    def __post_init__(self) -> None:
        if self.llm_mode not in LLM_MODES:
            raise ValueError(f"FSM_LLM_MODE must be one of {LLM_MODES}, got {self.llm_mode!r}")
        if self.effort not in EFFORT_LEVELS:
            raise ValueError(f"FSM_EFFORT must be one of {EFFORT_LEVELS}, got {self.effort!r}")
        if self.max_repairs < 0:
            raise ValueError(f"FSM_MAX_REPAIRS must be >= 0, got {self.max_repairs}")
        if self.max_rows < 1:
            raise ValueError(f"FSM_MAX_ROWS must be >= 1, got {self.max_rows}")
        for var, value in (
            ("FSM_QUERY_TIMEOUT_S", self.query_timeout_s),
            ("FSM_RULE_TIMEOUT_S", self.rule_timeout_s),
            ("FSM_LLM_TIMEOUT_S", self.llm_timeout_s),
        ):
            if not value > 0:  # also rejects NaN
                raise ValueError(f"{var} must be > 0, got {value}")

    @property
    def replay_dirs(self) -> tuple[Path, ...]:
        """Directories replay mode reads, in lookup order: the demo set (recorded from the real
        model) first, so it wins over a hand-authored test recording of the same request."""
        demo = (self.llm_demo_fixtures_dir,) if self.llm_demo_fixtures_dir else ()
        return (*demo, self.llm_fixtures_dir)

    @classmethod
    def from_env(cls, **overrides: object) -> Settings:
        _load_dotenv()
        env = os.environ
        s = cls(
            db_path=_resolve(env.get("FSM_DB_PATH", "var/fsm.db")),
            model=env.get("FSM_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL,
            llm_mode=env.get("FSM_LLM_MODE", "live") or "live",
            llm_fixtures_dir=_resolve(env.get("FSM_LLM_FIXTURES", "tests/fixtures/llm")),
            llm_demo_fixtures_dir=(
                _resolve(demo)
                if (demo := env.get("FSM_LLM_DEMO_FIXTURES", "tests/fixtures/llm_demo"))
                else None
            ),
            effort=env.get("FSM_EFFORT", "medium") or "medium",
            max_rows=_env_number("FSM_MAX_ROWS", "1000", int),
            query_timeout_s=_env_number("FSM_QUERY_TIMEOUT_S", "10", float),
            rule_timeout_s=_env_number("FSM_RULE_TIMEOUT_S", "60", float),
            llm_timeout_s=_env_number("FSM_LLM_TIMEOUT_S", "120", float),
            max_repairs=_env_number("FSM_MAX_REPAIRS", "2", int),
            # Unset = the default path; set but empty = logging off.
            events_path=_events_path(env.get("FSM_EVENTS_PATH", "var/events.jsonl")),
        )
        return replace(s, **overrides) if overrides else s  # type: ignore[arg-type]
