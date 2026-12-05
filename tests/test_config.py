"""Settings validation (T-42): bad values fail at startup with a clear message."""

from __future__ import annotations

import pytest

from fsm_assistant.config import Settings


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_repairs": -1}, "FSM_MAX_REPAIRS must be >= 0"),
        ({"max_rows": 0}, "FSM_MAX_ROWS must be >= 1"),
        ({"query_timeout_s": 0}, "FSM_QUERY_TIMEOUT_S must be > 0"),
        ({"rule_timeout_s": -5}, "FSM_RULE_TIMEOUT_S must be > 0"),
        ({"rule_timeout_s": float("nan")}, "FSM_RULE_TIMEOUT_S must be > 0"),
    ],
)
def test_out_of_range_values_are_rejected(kwargs, message):
    with pytest.raises(ValueError, match=message):
        Settings(**kwargs)


def test_zero_repairs_is_allowed():
    assert Settings(max_repairs=0).max_repairs == 0


@pytest.mark.parametrize(
    ("var", "value", "message"),
    [
        ("FSM_MAX_ROWS", "lots", "FSM_MAX_ROWS must be an integer, got 'lots'"),
        ("FSM_QUERY_TIMEOUT_S", "ten", "FSM_QUERY_TIMEOUT_S must be a number"),
        ("FSM_MAX_REPAIRS", "-1", "FSM_MAX_REPAIRS must be >= 0"),
    ],
)
def test_from_env_reports_the_variable(monkeypatch, var, value, message):
    monkeypatch.setenv(var, value)
    with pytest.raises(ValueError, match=message):
        Settings.from_env()
