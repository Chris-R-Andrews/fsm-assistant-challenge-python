"""Append-only usage log: one JSON line per event, for the online metrics (``evals/online.py``).

Privacy: only the whitelisted fields below are ever written, so result rows are never logged
(statuses, counts, latency, cost, model, a rule's holdout metrics). The free-text fields
(question, insight, SQL, rule clause) are logged exactly as typed and may contain whatever the
user entered. Lines are written with ``ensure_ascii=True`` so a reader may split on ``\n`` only.
Logging never fails the caller: a write error is logged at warning level and swallowed.
``path=None`` turns it off. The file is never rotated (delete it to reset); appends are locked
per process and rely on small single ``write`` appends being atomic across worker processes.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_MAX_TEXT = 4000

# type -> {field: accepted python type(s)}; anything else is dropped (and bad types too).
_NUM = (int, float)
EVENT_FIELDS: dict[str, dict[str, Any]] = {
    "answer_returned": {
        "question": str,
        "sql": str,
        "status": str,
        "repairs": int,
        "latency_ms": _NUM,
        "cost_usd": _NUM,
        "model": str,
        "row_count": int,
        "replayed": bool,
    },
    "sql_edited": {"from_sql": str, "sql": str, "row_count": int, "ok": bool},
    "rule_proposed": {
        "insight": str,
        "status": str,
        "where_clause": str,
        "repairs": int,
        "latency_ms": _NUM,
        "cost_usd": _NUM,
        "model": str,
        "replayed": bool,
        "precision": _NUM,
        "recall": _NUM,
        "alerts": int,
    },
    "rule_evaluated": {
        "where_clause": str,
        "precision": _NUM,
        "recall": _NUM,
        "alerts": int,
        "query_ms": _NUM,
    },
    "rule_saved": {
        "where_clause": str,
        "status": str,
        "precision": _NUM,
        "recall": _NUM,
        "alerts": int,
    },
}
# Events the browser may post itself (the rule book lives in its localStorage).
CLIENT_EVENT_TYPES = ("rule_saved",)


def type_ok(value: Any, kind: Any) -> bool:
    if isinstance(value, bool):  # bool is an int: only accept it where bool is asked for
        return kind is bool
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return isinstance(value, kind)


class EventLog:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()

    def log(self, type: str, session_id: str | None = None, **fields: Any) -> None:
        if self.path is None or type not in EVENT_FIELDS:
            return
        allowed = EVENT_FIELDS[type]
        clean = {
            k: (v[:_MAX_TEXT] if isinstance(v, str) else v)
            for k, v in fields.items()
            if k in allowed and v is not None and type_ok(v, allowed[k])
        }
        event = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "session_id": session_id[:64] if session_id else None,
            "type": type,
            **clean,
        }
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(event, ensure_ascii=True) + "\n")
        except Exception as e:  # never fail a request over the log
            log.warning("event log write failed: %s", e)
