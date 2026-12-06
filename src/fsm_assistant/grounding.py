"""Check that every number in a summary is backed by the query result (T-65).

The summary prompt says "use only the numbers in the result"; this checks it, deterministically.
A figure in the text is grounded when some number in the result rows (or the question, the
column names or the row count) equals it after one of the transformations a summary may
legitimately apply:

* as is, or ×100 (a fraction shown as a percentage), or /100 (cents shown as dollars);
* rounded to the precision the text shows (``0.28%`` matches ``0.0028``, ``20%`` ``19.74``).

Figures may carry a scale (``1.2k``, ``$2.5M``, ``1.5 million``). Ignored: dates, times and days
of the month (``2019-08-01``, ``14:30``, ``Oct 31``), years (1900–2100, no comma or decimal point)
and small whole numbers 0–12 (counts of months or categories, "7 of the 8 months"), which a
summary derives by counting rows rather than reading a value. Anything else that does not match
is reported, not removed: it is a signal for the reader, not a correction. Figures the summary
derives (a sum, a difference, "1 in 500") are reported too: the prompt asks for result numbers
only. The check cannot tell which column a figure came from, so a coincidental match passes.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import chain
from typing import Any

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE_TIME = re.compile(
    r"\d{4}-\d{2}(?:-\d{2})?(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|\d{1,2}:\d{2}"
    rf"|\b{_MONTH} \d{{1,2}}\b|\b\d{{1,2}} {_MONTH}"  # day of month: "Oct 31", "31 October"
)
_NUMBER = re.compile(
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(k|K|M|B|bn|thousand|million|billion)\b)?"
)
_SCALE = {
    "k": 1e3,
    "K": 1e3,
    "thousand": 1e3,
    "M": 1e6,
    "million": 1e6,
    "B": 1e9,
    "bn": 1e9,
    "billion": 1e9,
}
SMALL_INT = 12  # whole numbers up to this are not checked


@dataclass
class Grounding:
    checked: bool = False  # False when there was no text to check
    figures: int = 0  # figures checked (ignored ones not counted)
    ungrounded: list[str] = field(default_factory=list)  # figures as written, in order


@dataclass(frozen=True)
class _Figure:
    shown: str  # as written, e.g. "$2.5M" -> "2.5M"
    value: float
    tol: float  # half a unit of the shown precision, scaled
    plain: str  # the digits alone, e.g. "2.5"


def _figures(text: str) -> list[_Figure]:
    out = []
    for m in _NUMBER.finditer(_DATE_TIME.sub(" ", text)):
        digits, suffix = m.group(1), m.group(2)
        scale = _SCALE[suffix] if suffix else 1.0
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        out.append(
            _Figure(
                shown=m.group(0),
                value=float(digits.replace(",", "")) * scale,
                tol=(0.5 * 10**-decimals) * scale + 1e-9,
                plain=digits,
            )
        )
    return out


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
        values.update(f.value for f in _figures(t))
    return sorted(values)


def _ignored(f: _Figure) -> bool:
    if f.plain != f.shown or "." in f.plain:
        return False  # scaled ("2k") or decimal figures are always checked
    if "," in f.plain:
        return False  # "2,000" is a count, not a year
    return f.value <= SMALL_INT or 1900 <= f.value <= 2100


def _matches(f: _Figure, values: list[float]) -> bool:
    """Whether some value, as is, ×100 or /100, rounds to the figure at its shown precision."""
    for k in (1, 100, 0.01):
        i = bisect_left(values, (f.value - f.tol) / k)
        if i < len(values) and values[i] <= (f.value + f.tol) / k:
            return True
    return False


def check_grounding(
    text: str | None, rows: list[list[Any]], *, extra: list[Any] | None = None
) -> Grounding:
    """Figures in ``text`` that match no value in ``rows`` or ``extra`` (see the module doc)."""
    if not text:
        return Grounding()
    values = _source_values(chain(chain.from_iterable(rows), extra or []))
    figures = [f for f in _figures(text) if not _ignored(f)]
    missing = [f.shown for f in figures if not _matches(f, values)]
    return Grounding(checked=True, figures=len(figures), ungrounded=list(dict.fromkeys(missing)))
