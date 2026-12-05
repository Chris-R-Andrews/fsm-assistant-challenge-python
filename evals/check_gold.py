"""Check the gold set against a real database: ``uv run python -m evals.check_gold [--db PATH]``.

For every item with a ``cross_check_sql``, run the reference and the independently written
cross-check and require the scorer to call them equal (both ways round). Also require every
reference to pass the SQL guard, return at most ``max_rows`` rows (so a model's capped result can
match it). Ties at a top-N cut-off were checked by hand (see each item's ``checked``).
Exit 1 on any problem.
"""

from __future__ import annotations

import argparse
import sys
from contextlib import closing
from pathlib import Path

from fsm_assistant.config import Settings
from fsm_assistant.context import Context
from fsm_assistant.guard import GuardError, check_sql

from .gold import load_questions
from .run import run_reference
from .scorer import compare_results


def check(db_path: Path) -> list[str]:
    ctx = Context.from_settings(Settings(db_path=db_path, llm_mode="replay"))
    problems: list[str] = []
    with closing(ctx.connect()) as conn:
        for item in load_questions():
            for label, sql in (
                ("reference", item.reference_sql),
                ("cross_check", item.cross_check_sql),
            ):
                if sql:
                    try:
                        check_sql(sql, ctx.schema, max_rows=ctx.settings.max_rows)
                    except GuardError as e:
                        problems.append(f"{item.id}: {label} rejected by the guard: {e.reason}")
            if not item.reference_sql:
                continue
            ref = run_reference(conn, item.reference_sql)
            if ref.row_count > ctx.settings.max_rows:
                problems.append(f"{item.id}: reference returns {ref.row_count} rows (> cap)")
            if not ref.rows:
                problems.append(f"{item.id}: reference returns no rows")
            if not item.cross_check_sql:
                if item.expect == "answer":
                    problems.append(f"{item.id}: answer item without cross_check_sql")
                continue
            cc = run_reference(conn, item.cross_check_sql)
            for a, b, way in ((ref, cc, "cross-check vs reference"), (cc, ref, "reverse")):
                m = compare_results(
                    a.columns, a.rows, b.columns, b.rows,
                    ordered=item.ordered, scale_ok=False,
                )  # fmt: skip
                if not m.match:
                    problems.append(f"{item.id}: {way}: {m.reason}")
            print(f"  ok {item.id:12} {ref.row_count} row(s): {str(ref.rows[:2])[:80]}")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.check_gold")
    p.add_argument("--db", type=Path, default=Settings(llm_mode="replay").db_path)
    a = p.parse_args(argv)
    if not a.db.exists():
        print(f"check_gold: database not found: {a.db} (run `make setup`)", file=sys.stderr)
        return 2
    problems = check(a.db)
    for line in problems:
        print("PROBLEM", line)
    print(f"check_gold: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
