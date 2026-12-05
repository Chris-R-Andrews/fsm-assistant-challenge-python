"""Build the indexed working copy of the provided database (``make setup``).

Copies ``data/data.db`` byte-for-byte to ``var/fsm.db`` (never opening the original for
writing), then opens the *copy* read-write to add indexes and run ANALYZE. The app and the
evals query the copy, read-only.

    uv run python scripts/build_working_db.py [--source data/data.db] [--dest var/fsm.db] [--force]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

INDEXES = [
    ("ix_transactions_card_date", "transactions", "card_id, date"),
    ("ix_transactions_merchant", "transactions", "merchant_id"),
    ("ix_transactions_date", "transactions", "date"),
    ("ix_transactions_location", "transactions", "merchant_location_id"),
    ("ix_cards_user", "cards", "user_id"),
    ("ix_merchants_mcc", "merchants", "mcc"),
    ("ix_merchant_locations_merchant", "merchant_locations", "merchant_id"),
    # fraud_labels.transaction_id is its PRIMARY KEY, so it is already indexed.
]


def build(source: Path, dest: Path, force: bool = False) -> dict[str, float]:
    source, dest = source.resolve(), dest.resolve()
    if not source.exists():
        raise SystemExit(f"source database not found: {source}")
    if source == dest:
        raise SystemExit("refusing to index the provided database in place")
    if dest.exists() and not force and dest.stat().st_mtime >= source.stat().st_mtime:
        print(f"{dest} is up to date (use --force to rebuild)")
        return {}

    started = time.monotonic()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    shutil.copyfile(source, tmp)  # plain byte copy; the source is only ever read
    copied = time.monotonic()

    conn = sqlite3.connect(tmp)
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        for name, table, cols in INDEXES:
            t0 = time.monotonic()
            conn.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
            print(f"  index {name:34s} {time.monotonic() - t0:6.1f}s")
        conn.execute("ANALYZE")
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, dest)
    done = time.monotonic()
    stats = {
        "copy_s": round(copied - started, 1),
        "index_s": round(done - copied, 1),
        "total_s": round(done - started, 1),
        "size_mib": round(dest.stat().st_size / 2**20, 1),
    }
    print(f"built {dest}: {stats}")
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", type=Path, default=REPO / "data" / "data.db")
    ap.add_argument(
        "--dest", type=Path, default=Path(os.environ.get("FSM_DB_PATH", REPO / "var" / "fsm.db"))
    )
    ap.add_argument("--force", action="store_true", help="rebuild even if the copy is up to date")
    args = ap.parse_args(argv)
    dest = args.dest if args.dest.is_absolute() else REPO / args.dest
    build(args.source, dest, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
