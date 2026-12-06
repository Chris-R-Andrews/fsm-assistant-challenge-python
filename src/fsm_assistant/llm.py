"""Claude client wrapper with three modes, usage accounting and cost estimates.

Modes (``FSM_LLM_MODE``):

* ``live``   — call the Messages API.
* ``record`` — call the backend and write each response to the fixtures directory.
* ``replay`` — never touch the network; read the response recorded for this exact request.

Recorded responses are keyed by a stable hash of the model and the full request body (system
prompt, messages, output schema, thinking/effort settings). Any change to a prompt changes the
key, so stale recordings fail loudly as "no recording" instead of silently answering a different
question. File format: see ``tests/agent-guide.md``.

Request shape (decided in CLAUDE.md / TODO T-20): adaptive thinking, explicit effort, prompt
caching on the stable system prefix (instructions + schema), structured JSON output, and the
server-side refusal fallback (``fallbacks: "default"``) on the models that support it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

HAND_AUTHORED = "hand-authored"  # fixture `source` for scripted (not recorded) responses
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept the server-side `fallbacks: "default"` parameter. Haiku has no server-side
# fallback (a refusal there stays a refusal).
FALLBACK_MODELS = frozenset(
    {
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-opus-5",
        "claude-fable-5-2",
        "claude-fable-5-1",
    }
)


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    cache_write_per_mtok: float  # 5-minute TTL writes: 1.25x input
    selectable: bool = True  # offered in the UI model picker


# USD per million tokens, first-party API list prices (claude-api skill, cached 2026-11-03).
# Haiku 5.5 cache read/write are 0.1x / 1.25x input (claude-api skill, re-checked 2026-12-06;
# the first live run's costs follow from its token counts at these prices).
MODELS: dict[str, ModelInfo] = {
    m.id: m
    for m in (
        ModelInfo("claude-sonnet-5-5", "Claude Sonnet 5.5", 2.00, 10.00, 0.10, 2.50),
        ModelInfo("claude-opus-5-5", "Claude Opus 5.5", 4.00, 20.00, 0.20, 5.00),
        ModelInfo("claude-haiku-5-5", "Claude Haiku 5.5", 0.10, 0.50, 0.01, 0.125),
        # Fallback targets: a refused request may be served by one of these.
        ModelInfo("claude-sonnet-5", "Claude Sonnet 5", 2.00, 10.00, 0.20, 2.50, False),
        ModelInfo("claude-opus-5", "Claude Opus 5", 5.00, 25.00, 0.50, 6.25, False),
        ModelInfo("claude-opus-4-8", "Claude Opus 4.8", 5.00, 25.00, 0.50, 6.25, False),
    )
}


class LLMError(Exception):
    """The model could not be called (no key, API error, no recording in replay mode)."""


class NoRecording(LLMError):
    """Replay mode found no recorded response for this request."""

    def __init__(self, key: str, path: Path):
        super().__init__(
            "Replay mode: no recorded response for this request. Add an API key to run it live."
        )
        self.key = key
        self.path = path
        logging.getLogger(__name__).warning("no recording: key %s, looked for %s", key, path)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_creation_input_tokens + other.cache_creation_input_tokens,
            self.cache_read_input_tokens + other.cache_read_input_tokens,
            round(self.cost_usd + other.cost_usd, 6),
            self.calls + other.calls,
        )


def estimate_cost(model: str, usage: dict[str, int]) -> float:
    info = MODELS.get(model)
    if info is None:
        return 0.0
    m = 1_000_000
    return round(
        usage.get("input_tokens", 0) * info.input_per_mtok / m
        + usage.get("output_tokens", 0) * info.output_per_mtok / m
        + usage.get("cache_creation_input_tokens", 0) * info.cache_write_per_mtok / m
        + usage.get("cache_read_input_tokens", 0) * info.cache_read_per_mtok / m,
        6,
    )


@dataclass
class LLMResult:
    text: str
    data: dict[str, Any] | None  # parsed JSON when a schema was requested
    stop_reason: str
    refusal_category: str | None
    model: str  # the model that served the response (may be a fallback model)
    usage: Usage
    latency_ms: float
    replayed: bool = False
    hand_authored: bool = False  # replayed from a fixture whose ``source`` is "hand-authored"

    @property
    def refused(self) -> bool:
        return self.stop_reason == "refusal"


def as_text(value: Any) -> str:
    """A free-text field of model output as a string: null is ``""``, other values ``str()``.

    Structured output should make these strings already; a stray number or null must not become
    an ``AttributeError`` (a 500) downstream.
    """
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def as_text_list(value: Any) -> list[str]:
    """A list-of-strings field of model output; a lone string becomes a one-item list."""
    if value is None:
        return []
    if isinstance(value, list):
        return [as_text(v) for v in value]
    return [as_text(value)]


# A backend takes the request body and returns the normalised response dict:
# {"model", "stop_reason", "stop_details": {"category", "explanation"} | None, "text",
#  "usage": {input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens}}
class Backend(Protocol):
    def __call__(self, params: dict[str, Any]) -> dict[str, Any]: ...


class AnthropicBackend:
    """Calls the Messages API (beta namespace, for the server-side fallback parameter)."""

    def __init__(self, client: Any | None = None, timeout_s: float = 120.0):
        self._client = client
        self.timeout_s = timeout_s

    def _get_client(self) -> Any:
        if self._client is None:
            import anthropic

            try:
                # A bound on every request (the SDK default is 600 s with 2 retries), so one
                # hung call cannot run for ever; none of this goes into the request body.
                self._client = anthropic.Anthropic(timeout=self.timeout_s, max_retries=1)
            except Exception as e:  # missing credentials surface here or on first call
                raise LLMError(f"Anthropic client could not be created: {e}") from e
        return self._client

    def __call__(self, params: dict[str, Any]) -> dict[str, Any]:
        import anthropic

        client = self._get_client()
        try:
            resp = client.beta.messages.create(**params)
        except anthropic.AuthenticationError as e:
            raise LLMError(
                "Anthropic API rejected the credentials. Check ANTHROPIC_API_KEY."
            ) from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"Anthropic API rejected the request: {e.message}") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Anthropic API rate limit reached. Retry shortly.") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError(f"Anthropic API unreachable: {e}") from e
        except TypeError as e:  # e.g. no credentials configured at all
            raise LLMError(f"Anthropic client error: {e}") from e

        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        details = getattr(resp, "stop_details", None)
        u = resp.usage
        return {
            "model": resp.model,
            "stop_reason": resp.stop_reason,
            "stop_details": (
                {
                    "category": getattr(details, "category", None),
                    "explanation": getattr(details, "explanation", None),
                }
                if details is not None
                else None
            ),
            "text": text,
            "usage": {
                "input_tokens": u.input_tokens or 0,
                "output_tokens": u.output_tokens or 0,
                "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
                "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
            },
            "request_id": getattr(resp, "_request_id", None),
        }


def iter_recordings(*fixtures_dirs: Path) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """(request, response) of each readable recording in the directories; bad files skipped."""
    for path in (p for d in fixtures_dirs for p in d.glob("*.json")):
        try:
            doc = json.loads(path.read_text("utf-8"))
            request, response = doc["request"], doc["response"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(request, dict) and isinstance(response, dict):
            yield request, response


def recorded_models(*fixtures_dirs: Path) -> set[str]:
    """Models that have at least one replay recording in ``fixtures_dirs`` (the request's model)."""
    return {str(req.get("model")) for req, _ in iter_recordings(*fixtures_dirs)}


def request_key(params: dict[str, Any]) -> str:
    """Stable hash of the full request body (model included)."""
    canonical = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:20]


@dataclass
class LLMClient:
    mode: str = "live"
    fixtures_dir: Path | None = None
    backend: Backend | None = None
    effort: str = "medium"
    max_tokens: int = 16000
    source_label: str = "recorded"  # written into record-mode files (HAND_AUTHORED by scripts)
    # Replay only: further directories searched after ``fixtures_dir`` (the keyless demo set).
    extra_fixtures_dirs: tuple[Path, ...] = ()
    # Record only: replay a request already recorded in ``fixtures_dir`` instead of calling the
    # API again, so a cut-short recording run resumes where it stopped (never for evals).
    reuse_recordings: bool = False
    timeout_s: float = 120.0  # per model request, live backend only

    def __post_init__(self) -> None:
        if self.mode in ("replay", "record") and self.fixtures_dir is None:
            raise ValueError(f"{self.mode} mode needs a fixtures_dir")
        if self.backend is None and self.mode != "replay":
            self.backend = AnthropicBackend(timeout_s=self.timeout_s)

    def build_params(
        self,
        *,
        model: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        output_config: dict[str, Any] = {"effort": effort or self.effort}
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "thinking": {"type": "adaptive"},
            "output_config": output_config,
            # The system prompt (instructions + schema) is identical for every request of a
            # kind, so it is the cached prefix; the question goes after it in `messages`.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
        }
        if model in FALLBACK_MODELS:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    def call(
        self,
        *,
        model: str,
        system: str,
        user: str,
        schema: dict[str, Any] | None = None,
        effort: str | None = None,
    ) -> LLMResult:
        params = self.build_params(
            model=model, system=system, user=user, schema=schema, effort=effort
        )
        key = request_key(params)
        started = time.monotonic()
        replayed = hand_authored = False

        reuse = (
            self.reuse_recordings
            and self.mode == "record"
            and (self.fixtures_dir / f"{key}.json").is_file()  # type: ignore[operator]
        )
        if self.mode == "replay" or reuse:
            assert self.fixtures_dir is not None
            name = f"{key}.json"
            for d in (self.fixtures_dir, *self.extra_fixtures_dirs):
                try:
                    text = (d / name).read_text("utf-8")
                    break
                except FileNotFoundError:
                    continue
            else:
                raise NoRecording(key, self.fixtures_dir / name)
            doc = json.loads(text)
            raw = doc["response"]
            replayed = True
            hand_authored = doc.get("source") == HAND_AUTHORED
        else:
            assert self.backend is not None
            raw = self.backend(params)
            if self.mode == "record":
                self._write(key, params, raw)

        return self._to_result(raw, started, replayed, hand_authored, schema is not None)

    def _write(self, key: str, params: dict[str, Any], raw: dict[str, Any]) -> None:
        assert self.fixtures_dir is not None
        self.fixtures_dir.mkdir(parents=True, exist_ok=True)
        doc = {"key": key, "source": self.source_label, "request": params, "response": raw}
        (self.fixtures_dir / f"{key}.json").write_text(
            json.dumps(doc, indent=2, ensure_ascii=False) + "\n", "utf-8"
        )

    @staticmethod
    def _to_result(
        raw: dict[str, Any], started: float, replayed: bool, hand_authored: bool, want_json: bool
    ) -> LLMResult:
        usage_raw = raw.get("usage") or {}
        model = raw.get("model", "")
        usage = Usage(
            input_tokens=usage_raw.get("input_tokens", 0),
            output_tokens=usage_raw.get("output_tokens", 0),
            cache_creation_input_tokens=usage_raw.get("cache_creation_input_tokens", 0),
            cache_read_input_tokens=usage_raw.get("cache_read_input_tokens", 0),
            cost_usd=estimate_cost(model, usage_raw),
            calls=1,
        )
        stop_reason = raw.get("stop_reason") or ""
        details = raw.get("stop_details") or {}
        text = raw.get("text") or ""
        data = None
        if want_json and stop_reason != "refusal" and text:
            try:
                parsed = json.loads(text)
                data = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                data = None
        return LLMResult(
            text=text,
            data=data,
            stop_reason=stop_reason,
            refusal_category=details.get("category") if stop_reason == "refusal" else None,
            model=model,
            usage=usage,
            latency_ms=round((time.monotonic() - started) * 1000, 1),
            replayed=replayed,
            hand_authored=hand_authored,
        )


class ScriptedBackend:
    """Answers from a list of canned responses, in order — for authoring replay fixtures.

    Each item is either a dict (the JSON object the model would return) or a str (plain text).
    Usage numbers are plausible placeholders, flagged as such by the fixture's ``source``.
    """

    def __init__(self, responses: list[dict[str, Any] | str], model_override: str | None = None):
        self._responses = list(responses)
        self._model_override = model_override

    def __call__(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self._responses:
            raise LLMError("ScriptedBackend ran out of responses")
        item = self._responses.pop(0)
        if isinstance(item, dict) and item.get("__refusal__"):
            return {
                "model": self._model_override or params["model"],
                "stop_reason": "refusal",
                "stop_details": {"category": item.get("category"), "explanation": None},
                "text": "",
                "usage": {
                    "input_tokens": 40,
                    "output_tokens": 0,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 2100,
                },
            }
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return {
            "model": self._model_override or params["model"],
            "stop_reason": "end_turn",
            "stop_details": None,
            "text": text,
            "usage": {
                "input_tokens": 60 + len(params["messages"][0]["content"]) // 4,
                "output_tokens": 120 + len(text) // 4,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 2100,
            },
        }

    @property
    def remaining(self) -> int:
        return len(self._responses)
