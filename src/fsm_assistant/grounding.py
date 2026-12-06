"""Check that every number in a summary is backed by the query result (T-65).

The summary prompt says "use only the numbers in the result"; this checks it, deterministically.
A figure in the text is grounded when some number in the result rows (or the question, the
column names or the row count) equals it after one of the transformations a summary may
legitimately apply:

* as is, or ×100 (a fraction shown as a percentage), or /100 (cents shown as dollars);
* rounded to the precision the text shows (``0.28%`` matches ``0.0028``, ``20%`` ``19.74``).

Ignored: dates and times (``2019-08-01``, ``14:30``), years (1900–2100 without a decimal point)
and small whole numbers 0–12 (counts of months or categories, "7 of the 8 months"), which a
summary derives by counting rows rather than reading a value. Anything else that does not match
is reported, not removed: it is a signal for the reader, not a correction.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import chain
from typing import Any

_DATE_TIME = re.compile(r"\d{4}-\d{2}(?:-\d{2})?(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|\d{1,2}:\d{2}")
_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
SMALL_INT = 12  # whole numbers up to this are not checked


@dataclass
class Grounding:
    checked: bool = False  # False when there was no text to check
    ungrounded: list[str] = field(default_factory=list)  # figures as written, in order


def _numbers(text: str) -> list[str]:
    return _NUMBER.findall(_DATE_TIME.sub(" ", text))


def _value(token: str) -> float:
    return float(token.replace(",", ""))


def _source_values(sources: Iterable[Any]) -> list[float]:
    """Every number in the sources, sorted (string cells parsed once per distinct value)."""
    values: set[float] = set()
    texts: set[str] = set()
    for v in sources:
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, int | float):
            values.add(abs(float(v)))
        else:
            texts.add(str(v))
    for t in texts:
        values.update(_value(tok) for tok in _numbers(t))
    return sorted(values)


def _ignored(token: str) -> bool:
    if "." in token:
        return False
    n = _value(token)
    return n <= SMALL_INT or 1900 <= n <= 2100


def _matches(token: str, values: list[float]) -> bool:
    """Whether some value, as is, ×100 or /100, rounds to ``token`` at its shown precision."""
    n = _value(token)
    decimals = len(token.split(".")[1]) if "." in token else 0
    tol = 0.5 * 10**-decimals + 1e-9
    for k in (1, 100, 0.01):
        i = bisect_left(values, (n - tol) / k)
        if i < len(values) and values[i] <= (n + tol) / k:
            return True
    return False


def check_grounding(
    text: str | None, rows: list[list[Any]], *, extra: list[Any] | None = None
) -> Grounding:
    """Figures in ``text`` that match no value in ``rows`` or ``extra`` (see the module doc)."""
    if not text:
        return Grounding()
    values = _source_values(chain(chain.from_iterable(rows), extra or []))
    missing = [t for t in _numbers(text) if not _ignored(t) and not _matches(t, values)]
    return Grounding(checked=True, ungrounded=list(dict.fromkeys(missing)))
