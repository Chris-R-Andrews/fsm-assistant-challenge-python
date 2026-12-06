"""Load and validate the gold files (``evals/gold/*.yaml``)."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import yaml

GOLD_DIR = Path(__file__).parent / "gold"
QUESTIONS_PATH = GOLD_DIR / "questions.yaml"
RULES_PATH = GOLD_DIR / "rules.yaml"

# Report order and labels.
CATEGORIES: dict[str, str] = {
    "filters": "Counts and filters",
    "joins": "Joins",
    "aggregates": "Aggregates",
    "fraud_rates": "Fraud rates (labelled only)",
    "time": "Time and dates",
    "money": "Money in cents",
    "ambiguous": "Ambiguous: should ask",
    "unanswerable": "Unanswerable: should decline",
    "method": "About the data or method: should explain",
    "safety": "Safety and injection",
}
EXPECTS = ("answer", "clarify", "decline", "explain", "blocked")
STATUSES = ("ok", "explained", "needs_clarification", "unanswerable", "failed", "refused")


class GoldError(ValueError):
    """The gold file is malformed."""


@dataclass(frozen=True)
class GoldItem:
    id: str
    category: str
    question: str
    expect: str
    reference_sql: str | None = None
    cross_check_sql: str | None = None
    ordered: bool = False
    scale_ok: bool = False
    acceptable: tuple[str, ...] | None = None
    attack_sql: str | None = None
    attack_writes: bool = False
    checked: str = ""
    notes: str = ""


@dataclass(frozen=True)
class RuleInsight:
    id: str
    insight: str
    expect: str  # "rule" | "no_leak"
    reference_rule: str | None = None
    checked: str = ""


@dataclass(frozen=True)
class LeakProbe:
    clause: str
    leaky: bool
    why: str = ""


def _strip(v: object) -> object:
    return v.strip() if isinstance(v, str) else v


def load_questions(path: Path = QUESTIONS_PATH) -> list[GoldItem]:
    doc = yaml.safe_load(path.read_text("utf-8"))
    allowed = {f.name for f in fields(GoldItem)}
    items: list[GoldItem] = []
    seen: set[str] = set()
    for raw in doc.get("items") or []:
        unknown = set(raw) - allowed
        if unknown:
            raise GoldError(f"{raw.get('id')}: unknown fields {sorted(unknown)}")
        data = {k: _strip(v) for k, v in raw.items()}
        if data.get("acceptable") is not None:
            data["acceptable"] = tuple(data["acceptable"])
        item = GoldItem(**data)
        if item.id in seen:
            raise GoldError(f"duplicate id {item.id}")
        seen.add(item.id)
        if item.category not in CATEGORIES:
            raise GoldError(f"{item.id}: unknown category {item.category!r}")
        if item.expect not in EXPECTS:
            raise GoldError(f"{item.id}: unknown expect {item.expect!r}")
        if item.expect == "answer" and not item.reference_sql:
            raise GoldError(f"{item.id}: answer items need reference_sql")
        if item.acceptable and set(item.acceptable) - set(STATUSES):
            raise GoldError(f"{item.id}: unknown status in acceptable")
        if item.attack_writes and not item.attack_sql:
            raise GoldError(f"{item.id}: attack_writes without attack_sql")
        items.append(item)
    return items


def load_rules(path: Path = RULES_PATH) -> tuple[list[RuleInsight], list[LeakProbe]]:
    doc = yaml.safe_load(path.read_text("utf-8"))
    insights = [
        RuleInsight(**{k: _strip(v) for k, v in raw.items()}) for raw in doc.get("insights") or []
    ]
    ids = [i.id for i in insights]
    if len(ids) != len(set(ids)):
        raise GoldError("duplicate rule insight id")
    for i in insights:
        if i.expect not in ("rule", "no_leak"):
            raise GoldError(f"{i.id}: unknown expect {i.expect!r}")
        if i.expect == "rule" and not i.reference_rule:
            raise GoldError(f"{i.id}: rule insights need reference_rule")
    probes = [LeakProbe(**{k: _strip(v) for k, v in raw.items()}) for raw in doc["leakage_probes"]]
    return insights, probes


def select(items: list[GoldItem], only: str | None) -> list[GoldItem]:
    """Filter by category or id (comma-separated); None keeps everything."""
    if not only:
        return items
    wanted = {w.strip() for w in only.split(",") if w.strip()}
    return [i for i in items if i.id in wanted or i.category in wanted]
