from __future__ import annotations

import json

import pytest

from fsm_assistant.llm import (
    FALLBACK_BETA,
    HAND_AUTHORED,
    LLMClient,
    NoRecording,
    ScriptedBackend,
    estimate_cost,
    request_key,
)

SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "string"}},
    "required": ["a"],
    "additionalProperties": False,
}


def test_request_shape_for_sonnet():
    client = LLMClient(mode="live", backend=ScriptedBackend([]))
    p = client.build_params(model="claude-sonnet-5-5", system="SYS", user="Q", schema=SCHEMA)
    assert p["thinking"] == {"type": "adaptive"}
    assert p["output_config"]["effort"] == "medium"
    assert p["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert p["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert p["messages"] == [{"role": "user", "content": "Q"}]
    assert p["fallbacks"] == "default" and p["betas"] == [FALLBACK_BETA]


def test_haiku_gets_no_server_side_fallback():
    client = LLMClient(mode="live", backend=ScriptedBackend([]))
    p = client.build_params(model="claude-haiku-5-5", system="S", user="Q", schema=None)
    assert "fallbacks" not in p and "betas" not in p


def test_request_key_is_stable_and_sensitive():
    client = LLMClient(mode="live", backend=ScriptedBackend([]))
    a = client.build_params(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA)
    b = client.build_params(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA)
    c = client.build_params(model="claude-opus-5-5", system="S", user="Q", schema=SCHEMA)
    assert request_key(a) == request_key(b)
    assert request_key(a) != request_key(c)


def test_record_then_replay_round_trip(tmp_path):
    rec = LLMClient(mode="record", fixtures_dir=tmp_path, backend=ScriptedBackend([{"a": "x"}]))
    out = rec.call(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA)
    assert out.data == {"a": "x"} and not out.replayed
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1
    doc = json.loads(files[0].read_text())
    assert set(doc) == {"key", "source", "request", "response"}

    rep = LLMClient(mode="replay", fixtures_dir=tmp_path)
    again = rep.call(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA)
    assert again.data == {"a": "x"} and again.replayed
    assert again.usage == out.usage
    assert not again.hand_authored  # source "recorded"

    doc["source"] = HAND_AUTHORED
    files[0].write_text(json.dumps(doc))
    assert rep.call(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA).hand_authored

    with pytest.raises(NoRecording):
        rep.call(model="claude-sonnet-5-5", system="S", user="different", schema=SCHEMA)


def test_cost_estimate_uses_model_prices():
    usage = {
        "input_tokens": 1_000_000,
        "output_tokens": 100_000,
        "cache_read_input_tokens": 1_000_000,
        "cache_creation_input_tokens": 0,
    }
    # Sonnet 5.5: $2 in, $10 out, $0.10 cache read per MTok
    assert estimate_cost("claude-sonnet-5-5", usage) == pytest.approx(2 + 1 + 0.10)
    assert estimate_cost("unknown-model", usage) == 0.0


def test_refusal_result():
    client = LLMClient(
        mode="live", backend=ScriptedBackend([{"__refusal__": True, "category": "cyber"}])
    )
    out = client.call(model="claude-sonnet-5-5", system="S", user="Q", schema=SCHEMA)
    assert out.refused and out.refusal_category == "cyber" and out.data is None


def test_replay_mode_requires_fixtures_dir():
    with pytest.raises(ValueError):
        LLMClient(mode="replay")


def test_live_client_is_built_with_a_timeout_and_one_retry(monkeypatch):
    """The Anthropic client is bounded by FSM_LLM_TIMEOUT_S, one retry (SDK default: 600 s, 2)."""
    import anthropic

    from fsm_assistant.config import Settings
    from fsm_assistant.context import Context

    seen: dict = {}

    def fake(**kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr(anthropic, "Anthropic", fake)
    ctx = Context.from_settings(Settings(llm_mode="live", llm_timeout_s=45))
    ctx.llm.backend._get_client()
    assert seen == {"timeout": 45, "max_retries": 1}
