"""A small hand-seeded database built from ``data/schema.sql`` — no real data.

26 transactions across both sides of the time split, with refunds, errors, labelled fraud,
labelled non-fraud and unlabelled rows. The expected rule scores in ``tests/test_rules.py``
were worked out by hand from the TRANSACTIONS table below; change a row and re-derive them.

    uv run python tests/fixtures/fixture_db.py /path/to/fixture.db
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCHEMA_SQL = REPO / "data" / "schema.sql"

USERS = [
    # id, birth_date, gender, address, lat, long, per_capita, yearly, debt (cents), credit_score
    (1, "1980-04-02", "Female", "1 Elm St", 40.71, -74.00, 3_000_000, 5_500_000, 1_200_000, 720),
    (2, "1992-11-20", "Male", "9 Oak Ave", 34.05, -118.24, 2_500_000, 4_000_000, 2_600_000, 640),
    (3, "1975-07-15", "Female", "77 Pine Rd", 41.88, -87.63, 4_100_000, 9_000_000, 500_000, 790),
]

CARDS = [
    # id, user_id, brand, type, expires, has_chip, limit (cents), acct_open, pin_year, dark_web
    (1, 1, "Visa", "Credit", "2022-12-01", 1, 1_500_000, "2010-03-01", 2015, 0),
    (2, 1, "Mastercard", "Debit", "2021-06-01", 1, 800_000, "2012-08-01", 2012, 1),
    (3, 2, "Amex", "Credit", "2023-01-01", 0, 2_000_000, "2016-05-01", 2018, 1),
    (4, 3, "Visa", "Debit (Prepaid)", "2020-09-01", 1, 50_000, "2018-02-01", 2018, 0),
]

MCC_CODES = [
    (5411, "Grocery Stores, Supermarkets"),
    (5732, "Electronics Stores"),
    (4829, "Money Transfer"),
    (5812, "Eating Places and Restaurants"),
]

MERCHANTS = [
    (1, "Fresh Grocer", 5411),
    (2, "Volt Electronics", 5732),
    (3, "QuickWire", 4829),
    (4, "Corner Bistro", 5812),
]

MERCHANT_LOCATIONS = [
    (1, 1, "New York", "NY", 10001),
    (2, 2, "Online", None, None),
    (3, 3, "Online", None, None),
    (4, 4, "Chicago", "IL", 60601),
]

CHIP, ONLINE, SWIPE = "Chip Transaction", "Online Transaction", "Swipe Transaction"

# id, date, card_id, amount_cents, type, merchant_id, location_id, errors, label
# label: 1 fraud, 0 not fraud, None = no fraud_labels row (unlabelled)
TRANSACTIONS = [
    # discovery window: 2019-01-01 .. 2019-07-31
    (1, "2019-01-05 10:00:00", 1, 1_250, CHIP, 1, 1, None, 0),
    (2, "2019-01-10 02:13:00", 1, 89_900, ONLINE, 2, 2, None, 1),
    (3, "2019-02-01 12:30:00", 2, 4_500, SWIPE, 4, 4, None, 0),
    (4, "2019-02-14 03:05:00", 2, 120_000, ONLINE, 2, 2, "Bad CVV", 1),
    (5, "2019-03-03 09:00:00", 3, -2_500, CHIP, 1, 1, None, 0),  # refund
    (6, "2019-03-15 23:40:00", 3, 75_000, ONLINE, 3, 3, None, None),
    (7, "2019-04-01 18:20:00", 4, 3_000, CHIP, 4, 4, None, 0),
    (8, "2019-04-20 14:00:00", 4, 60_000, SWIPE, 2, 2, None, 0),
    (9, "2019-05-05 08:45:00", 1, 2_200, CHIP, 1, 1, None, None),
    (10, "2019-05-18 01:10:00", 2, 99_000, ONLINE, 3, 3, "Bad PIN", 1),
    (11, "2019-06-01 19:00:00", 3, 1_800, SWIPE, 4, 4, None, 0),
    (12, "2019-06-11 11:11:00", 4, 51_000, CHIP, 2, 2, None, 0),
    (13, "2019-06-30 07:30:00", 1, 700, CHIP, 1, 1, "Insufficient Balance", 0),
    (14, "2019-07-04 20:00:00", 2, 3_300, ONLINE, 4, 4, None, None),
    (15, "2019-07-20 04:00:00", 3, 250_000, ONLINE, 2, 2, None, 1),
    (16, "2019-07-31 23:59:59", 4, 40_000, CHIP, 1, 1, None, 1),  # last second of discovery
    # holdout window: 2019-08-01 .. 2019-10-31
    (17, "2019-08-01 00:00:00", 1, 52_000, ONLINE, 2, 2, None, 1),  # first second of holdout
    (18, "2019-08-10 13:00:00", 2, 1_500, CHIP, 1, 1, None, 0),
    (19, "2019-08-22 22:00:00", 3, 80_000, ONLINE, 3, 3, None, 0),
    (20, "2019-09-02 15:00:00", 4, 65_000, SWIPE, 2, 2, None, None),
    (21, "2019-09-15 10:30:00", 1, 900, CHIP, 4, 4, "Technical Glitch", 0),
    (22, "2019-09-30 16:00:00", 2, -4_000, CHIP, 1, 1, None, 0),  # refund
    (23, "2019-10-10 03:30:00", 3, 30_000, ONLINE, 3, 3, "Bad CVV", 1),
    (24, "2019-10-31 23:00:00", 4, 110_000, ONLINE, 2, 2, None, 1),
    (25, "2019-10-15 12:00:00", 1, 2_500, SWIPE, 4, 4, None, None),
    (26, "2019-10-20 17:45:00", 2, 5_000, CHIP, 1, 1, None, 0),
]


def build_fixture_db(path: str | Path) -> Path:
    path = Path(path)
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA_SQL.read_text("utf-8"))
        conn.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?,?,?,?)", USERS)
        conn.executemany("INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?)", CARDS)
        conn.executemany("INSERT INTO mcc_codes VALUES (?,?)", MCC_CODES)
        conn.executemany("INSERT INTO merchants VALUES (?,?,?)", MERCHANTS)
        conn.executemany("INSERT INTO merchant_locations VALUES (?,?,?,?,?)", MERCHANT_LOCATIONS)
        conn.executemany(
            "INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", [t[:8] for t in TRANSACTIONS]
        )
        conn.executemany(
            "INSERT INTO fraud_labels VALUES (?, ?)",
            [(str(t[0]), t[8]) for t in TRANSACTIONS if t[8] is not None],  # TEXT ids, as real
        )
        conn.commit()
    finally:
        conn.close()
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "var" / "fixture.db"
    out.parent.mkdir(parents=True, exist_ok=True)
    print(build_fixture_db(out))
