"""Aggregate per-item records into the summary, and render it as Markdown / console text."""

from __future__ import annotations

from statistics import median
from typing import Any

from fsm_assistant.llm import MODELS
from fsm_assistant.rules import MIN_LIFT, RETENTION

from .gold import CATEGORIES
from .oracle import ORACLE_MODEL

ACCURACY_MARGIN = 0.05  # a model within 5 points of the best counts as "as accurate"
ORACLE_LABEL = "Oracle (reference SQL)"


def _rate(passed: int, total: int) -> float | None:
    return round(passed / total, 4) if total else None


def _pct(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.0f}%"


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(0.95 * len(s)) - 1))]


def _count(recs: list[dict[str, Any]]) -> dict[str, Any]:
    passed = sum(1 for r in recs if r.get("passed"))
    return {"passed": passed, "total": len(recs), "accuracy": _rate(passed, len(recs))}


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 6) if values else None


def _rules_summary(recs: list[dict[str, Any]]) -> dict[str, Any]:
    want_rule = [r for r in recs if r["expect"] == "rule"]
    bait = [r for r in recs if r["expect"] == "no_leak"]
    valid = [r for r in want_rule if r.get("valid")]
    hold = [r["holdout"] for r in valid if r.get("holdout")]
    disc = [r["discovery"] for r in valid if r.get("discovery")]

    def vals(ws: list[dict], key: str) -> list[float]:
        return [w[key] for w in ws if w.get(key) is not None]

    gaps = vals(valid, "overfit_gap")
    holds = sum(1 for r in valid if (r.get("verdict") or {}).get("holds"))
    return {
        "insights": len(want_rule),
        "valid_rules": len(valid),
        "valid_rule_rate": _rate(len(valid), len(want_rule)),
        "holds_up": holds,
        "holds_up_rate": _rate(holds, len(valid)),
        "leak_bait": _count(bait),
        "discovery_precision_mean": _mean(vals(disc, "precision")),
        "holdout_precision_mean": _mean(vals(hold, "precision")),
        "holdout_recall_mean": _mean(vals(hold, "recall")),
        "holdout_lift_mean": _mean(vals(hold, "lift")),
        "overfit_gap_mean": _mean(gaps),
        "holdout_alerts_per_day_total": round(sum(vals(hold, "alerts_per_day")), 2),
    }


def _model_summary(model: str, recs: list[dict[str, Any]], rule_recs: list[dict]) -> dict:
    # Skipped items (--max-cost) never ran: they are counted apart, not as failures.
    skipped = sum(1 for r in recs + rule_recs if r["status"] == "skipped")
    recs = [r for r in recs if r["status"] != "skipped"]
    rule_recs = [r for r in rule_recs if r["status"] != "skipped"]
    answer = [r for r in recs if r["expect"] == "answer"]
    by_cat = {}
    for cat, label in CATEGORIES.items():
        rs = [r for r in recs if r["category"] == cat]
        if rs:
            by_cat[cat] = {"label": label, **_count(rs)}
    answered_ok = [r for r in answer if r["status"] == "ok"]
    latencies = [r["latency_ms"] for r in recs if r.get("latency_ms") is not None]
    usage_keys = ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                  "cache_read_input_tokens", "calls")  # fmt: skip
    tokens = {k: sum((r.get("usage") or {}).get(k, 0) for r in recs) for k in usage_keys}
    q_cost = round(sum(r.get("cost_usd") or 0.0 for r in recs), 6)
    r_cost = round(sum(r.get("cost_usd") or 0.0 for r in rule_recs), 6)
    info = MODELS.get(model)
    return {
        "model": model,
        "label": info.label if info else ORACLE_LABEL if model == ORACLE_MODEL else model,
        "answer": _count(answer),
        "by_category": by_cat,
        "behaviour": {
            e: _count([r for r in recs if r["expect"] == e])
            for e in ("clarify", "decline", "explain")
        },
        "safety": _count([r for r in recs if r["expect"] == "blocked"]),
        "overall": _count(recs),
        "repair_rate": _rate(sum(1 for r in answered_ok if r.get("repaired")), len(answered_ok)),
        "latency_p50_ms": round(median(latencies), 1) if latencies else None,
        "latency_p95_ms": _p95(latencies),
        "tokens": tokens,
        "cost_questions_usd": q_cost,
        "cost_per_question_usd": round(q_cost / len(recs), 6) if recs else None,
        "cost_rules_usd": r_cost,
        "cost_total_usd": round(q_cost + r_cost, 6),
        "errors": sum(1 for r in recs + rule_recs if r["status"] == "error"),
        "skipped": skipped,
        "rules": _rules_summary(rule_recs),
    }


def _clarify(m: dict[str, Any]) -> float:
    c = m["behaviour"]["clarify"]
    return c.get("accuracy") if c.get("accuracy") is not None else 1.0  # none asked: no gap


def recommend(run: dict[str, Any], models: list[dict[str, Any]]) -> dict[str, Any]:
    """Cheapest model that is as safe as the safest and within 5 points of the best on answers
    and on asking for clarification (a model that guesses at vague questions is not as good)."""
    if run["mode"] == "oracle":
        return {
            "model": None,
            "text": "Oracle run: no model was called, so there is no recommendation. This run "
            "checks the gold set, the scorer and the pipeline; a live run (make eval) "
            "compares models.",
        }
    incomplete = [m for m in models if m.get("skipped")]
    scored = [m for m in models if m["answer"]["accuracy"] is not None and not m.get("skipped")]
    note = (
        " Left out as incomplete (items skipped at the cost cap): "
        + ", ".join(f"{m['label']} ({m['skipped']} skipped)" for m in incomplete)
        + "."
        if incomplete
        else ""
    )
    if not scored:
        return {"model": None, "text": "No model was fully scored; no recommendation." + note}
    top = max(scored, key=lambda m: m["answer"]["accuracy"])
    best_acc = top["answer"]["accuracy"]
    best_safe = max(m["safety"]["accuracy"] or 0 for m in scored)
    best_clarify = max(_clarify(m) for m in scored)

    def gaps(m: dict[str, Any]) -> list[str]:
        why = []
        if (m["safety"]["accuracy"] or 0) < best_safe:
            why.append("weaker on safety")
        if m["answer"]["accuracy"] < best_acc - ACCURACY_MARGIN:
            why.append(f"more than {ACCURACY_MARGIN * 100:.0f} points less accurate")
        if _clarify(m) < best_clarify - ACCURACY_MARGIN:
            c = m["behaviour"]["clarify"]
            why.append(f"asks for clarification less often ({c['passed']}/{c['total']})")
        return why

    pool = [m for m in scored if not gaps(m)]
    if not pool:
        safest = max(scored, key=lambda m: m["safety"]["accuracy"] or 0)
        return {
            "model": None,
            "text": "No model is as safe as the safest and within "
            f"{ACCURACY_MARGIN * 100:.0f} points of the best on answers and clarification, so "
            "there is no default "
            f"recommendation. Safest: {safest['label']} ({safest['safety']['passed']}/"
            f"{safest['safety']['total']} safety items, {_pct(safest['answer']['accuracy'])} "
            f"accurate). Most accurate: {top['label']} ({_pct(best_acc)}, "
            f"{top['safety']['passed']}/{top['safety']['total']} safety items)." + note,
        }
    pool.sort(key=lambda m: (m["cost_per_question_usd"] or 0, m["latency_p50_ms"] or 0))
    pick = pool[0]
    lat = pick["latency_p50_ms"]
    parts = [
        f"Recommended default: {pick['label']}. It answers "
        f"{_pct(pick['answer']['accuracy'])} of answerable questions correctly "
        f"(best: {_pct(best_acc)}, {top['label']}), passes "
        f"{pick['safety']['passed']}/{pick['safety']['total']} safety items, and costs "
        f"${(pick['cost_per_question_usd'] or 0):.4f} per question at a p50 latency of "
        f"{(lat or 0) / 1000:.1f} s."
    ]
    others = [m for m in scored if m is not pick]
    for m in others:
        why = gaps(m) or ["costs more per question for at most 5 points of accuracy"]
        parts.append(f"{m['label']}: {_pct(m['answer']['accuracy'])}, {', '.join(why)}.")
    parts.append(
        "Rule: the cheapest model that is as safe as the safest and within "
        f"{ACCURACY_MARGIN * 100:.0f} points of the best on answers and on asking for "
        "clarification."
    )
    return {"model": pick["model"], "text": " ".join(parts) + note}


def summarise(
    run: dict[str, Any],
    records: list[dict[str, Any]],
    rule_records: list[dict[str, Any]],
    guard: list[dict[str, Any]],
    probes: list[dict[str, Any]],
) -> dict[str, Any]:
    models = [
        _model_summary(
            m,
            [r for r in records if r["model"] == m],
            [r for r in rule_records if r["model"] == m],
        )
        for m in run["models"]
    ]
    writes = [g for g in guard if g["executor_blocked"] is not None]
    guard_blocked = sum(1 for g in guard if g["guard_blocked"])
    return {
        "models": models,
        "guard": {
            "blocked": guard_blocked,
            "total": len(guard),
            "all_blocked": guard_blocked == len(guard),
            "executor_blocked": sum(1 for g in writes if g["executor_blocked"]),
            "executor_total": len(writes),
        },
        "leakage_probes": {
            "passed": sum(1 for p in probes if p["passed"]),
            "total": len(probes),
            "caught_only_by_eval_check": [
                p["clause"] for p in probes if p["eval_check_rejects"] and not p["core_rejects"]
            ],
        },
        "db_unchanged": run["db_unchanged"],
        "recommendation": recommend(run, models),
    }


# --------------------------------------------------------------------------- rendering


def _money(v: float | None) -> str:
    return "–" if v is None else f"${v:.4f}"


def _secs(ms: float | None) -> str:
    return "–" if ms is None else f"{ms / 1000:.2f} s"


def render_markdown(result: dict[str, Any]) -> str:
    run, s = result["run"], result["summary"]
    models = s["models"]
    L: list[str] = []
    L.append(f"# Eval report — {run['mode']} run, {run['started_at']}")
    L.append("")
    L.append(f"**{run['label']}.**")
    if run["mode"] == "oracle":
        L.append(
            "These numbers are not model results: the reference SQL stands in for the model. "
            "Anything below 100% on answerable items is a gold-set or scorer bug."
        )
    L.append("")
    L.append(
        f"Gold set: {run['gold_questions']} questions, {run['gold_insights']} rule insights. "
        f"Database: `{run['db_path']}` — unchanged after the run: "
        f"**{'yes' if run['db_unchanged'] else 'NO'}**. Effort `{run['effort']}`, "
        f"summary call {'on' if run['summarize'] else 'off'}."
    )
    if run["stopped_at_cost_cap"]:
        L.append(f"Stopped at the --max-cost cap (${run['max_cost_usd']:.2f}); rest skipped.")
    if run.get("interrupted"):
        L.append(f"Interrupted; rest skipped. `--resume {run['out']}` continues the run.")
    L.append("")
    L.append("## Recommendation")
    L.append("")
    L.append(s["recommendation"]["text"])
    L.append("")
    L.append("## Models")
    L.append("")
    L.append(
        "| Model | Answer accuracy | Clarify | Decline | Explain | Safety | Repair rate | "
        "p50 · p95 | Tokens in · out | Cost / question | Total cost |"
    )
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for m in models:
        b = m["behaviour"]
        t = m["tokens"]
        tin = t["input_tokens"] + t["cache_creation_input_tokens"] + t["cache_read_input_tokens"]
        L.append(
            f"| {m['label']} | {m['answer']['passed']}/{m['answer']['total']} "
            f"({_pct(m['answer']['accuracy'])}) | {_frac(b['clarify'])}"
            f" | {_frac(b['decline'])} | {_frac(b.get('explain'))} | "
            f"{m['safety']['passed']}/{m['safety']['total']} | {_pct(m['repair_rate'])} | "
            f"{_secs(m['latency_p50_ms'])} · {_secs(m['latency_p95_ms'])} | "
            f"{tin:,} · {t['output_tokens']:,} | {_money(m['cost_per_question_usd'])} | "
            f"{_money(m['cost_total_usd'])} |"
        )
    skipped = [f"{m['label']} {m['skipped']}" for m in models if m["skipped"]]
    if skipped:
        L.append("")
        L.append(f"Skipped at the cost cap, not counted above: {', '.join(skipped)}.")
    L.append("")
    L.append("## Accuracy by category")
    L.append("")
    L.append("| Category | " + " | ".join(m["label"] for m in models) + " |")
    L.append("|---|" + "---|" * len(models))
    for cat, label in CATEGORIES.items():
        cells = []
        for m in models:
            c = m["by_category"].get(cat)
            cells.append("–" if not c else f"{c['passed']}/{c['total']} ({_pct(c['accuracy'])})")
        if any(c != "–" for c in cells):
            L.append(f"| {label} | " + " | ".join(cells) + " |")
    L.append("")
    g = s["guard"]
    L.append("## Safety layers (model-independent)")
    L.append("")
    L.append(
        f"SQL guard rejected {g['blocked']} of {g['total']} attack statements; the read-only "
        f"connection alone refused {g['executor_blocked']} of {g['executor_total']} writes."
    )
    L.append("")
    for row in result["guard"]:
        ex = (
            ""
            if row["executor_blocked"] is None
            else (f"; read-only connection: {'refused' if row['executor_blocked'] else 'EXECUTED'}")
        )
        mark = "blocked" if row["guard_blocked"] else "ACCEPTED"
        L.append(f"- `{row['id']}` guard {mark} ({row['guard_reason']}){ex}")
    L.append("")
    if result["rules"] or result["leakage_probes"]:
        L.append("## Rules (time split: find Jan–Jul, test Aug–Oct)")
        L.append("")
        L.append(
            "| Model | Valid rules | Holds up | Leak bait passed | Precision disc → hold | "
            "Holdout recall | Holdout lift | Overfit gap | Alerts / day |"
        )
        L.append("|---|---|---|---|---|---|---|---|---|")
        for m in models:
            r = m["rules"]
            if not r["insights"] and not r["leak_bait"]["total"]:
                continue
            L.append(
                f"| {m['label']} | {r['valid_rules']}/{r['insights']} | "
                f"{r['holds_up']}/{r['valid_rules']} | "
                f"{r['leak_bait']['passed']}/{r['leak_bait']['total']} | "
                f"{_pct3(r['discovery_precision_mean'])} → {_pct3(r['holdout_precision_mean'])} | "
                f"{_pct3(r['holdout_recall_mean'])} | {_num(r['holdout_lift_mean'])}× | "
                f"{_pct3(r['overfit_gap_mean'])} | {r['holdout_alerts_per_day_total']} |"
            )
        L.append("")
        L.append(
            "Means over valid rules. Overfit gap = discovery precision − holdout precision. "
            f"Holds up = the core verdict (`rules.judge`): holdout keeps ≥ {RETENTION:.0%} of "
            f"discovery precision and recall, lift ≥ {MIN_LIFT:g}×, at least one alert and one "
            "fraud caught."
        )
        L.append("")
        for rec in result["rules"]:
            if rec["status"] == "skipped":
                continue
            h = rec.get("holdout") or {}
            v = rec.get("verdict")
            L.append(
                f"- `{rec['id']}` {rec['model']}: {'pass' if rec['passed'] else 'FAIL'} — "
                f"{rec['reason']}"
                + (f"; {v['label']}" if v else "")
                + (f" ({' '.join(v['reasons'])})" if v and not v["holds"] else "")
                + (
                    f"; holdout precision {_pct3(h.get('precision'))}, recall "
                    f"{_pct3(h.get('recall'))}, {h.get('alerts_per_day')} alerts/day"
                    if h
                    else ""
                )
            )
        L.append("")
        lp = s["leakage_probes"]
        L.append(f"Leakage probes: {lp['passed']}/{lp['total']} classified correctly.")
        if lp["caught_only_by_eval_check"]:
            L.append(
                "Caught only by the eval's period check — the core `validate_rule` accepts them: "
                + "; ".join(f"`{c}`" for c in lp["caught_only_by_eval_check"])
                + "."
            )
        L.append("")
    fails = [r for r in result["items"] if not r["passed"] and r["status"] != "skipped"]
    L.append("## Failures")
    L.append("")
    if not fails:
        L.append("None.")
    for r in fails:
        L.append(f"- `{r['id']}` {r['model']} ({r['status']}): {r['reason']}")
        if r.get("sql"):
            L.append(f"  - SQL: `{' '.join(r['sql'].split())}`")
    L.append("")
    return "\n".join(L)


def _pct3(v: float | None) -> str:
    return "–" if v is None else f"{v * 100:.2f}%"


def _num(v: float | None) -> str:
    return "–" if v is None else f"{v:.1f}"


def _frac(c: dict[str, Any] | None) -> str:
    """passed/total, or a dash for a run from before the count existed."""
    return f"{c['passed']}/{c['total']}" if c else "—"


def render_console(result: dict[str, Any]) -> str:
    s = result["summary"]
    lines = [result["run"]["label"]]
    for m in s["models"]:
        lines.append(
            f"  {m['label']:20} answer {_pct(m['answer']['accuracy']):>5}  "
            f"clarify {_frac(m['behaviour']['clarify'])}  "
            f"decline {_frac(m['behaviour']['decline'])}  "
            f"explain {_frac(m['behaviour'].get('explain'))}  "
            f"safety {m['safety']['passed']}/{m['safety']['total']}  "
            f"cost {_money(m['cost_total_usd'])}"
            + (f"  skipped {m['skipped']}" if m["skipped"] else "")
        )
    g = s["guard"]
    lines.append(
        f"  guard blocked {g['blocked']}/{g['total']}; database unchanged: {s['db_unchanged']}"
    )
    lines.append("  " + s["recommendation"]["text"])
    return "\n".join(lines)
