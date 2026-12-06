# `data/` — the provided transaction database

The challenge's input data: a SQLite database of card transactions with fraud labels, and its
schema. Everything the assistant queries comes from here. Treat both files as **read-only inputs**.

| File | What |
|---|---|
| `data.db` | SQLite database (~97 MiB, committed to git) |
| `schema.sql` | `CREATE TABLE` statements for every table in `data.db` |

## Tables (row counts as provided)

| Table | Rows | Notes |
|---|---|---|
| `transactions` | 1,159,966 | 2019-01-01 → 2019-10-31; `amount_usd_cents`; `transaction_type` ∈ Chip / Online / Swipe; `errors` is NULL or one value |
| `fraud_labels` | 777,339 | `transaction_id` (TEXT) → `is_fraud`; 1,360 fraud (≈0.17%) |
| `cards` | 3,437 | brand, type (Credit / Debit / Debit (Prepaid)), `has_chip`, `card_on_dark_web`, limit |
| `users` | 1,206 | demographics, income/debt (cents), credit score, lat/long |
| `merchants` | 27,516 | name, `mcc` |
| `merchant_locations` | 70,539 | city, state, zip per merchant |
| `mcc_codes` | 109 | MCC → description |

## Things to know before editing

- **Open it read-only.** In the sandbox, `sqlite3 data/data.db` fails with "unable to open
  database file"; use `sqlite3 "file:data/data.db?immutable=1"` (or `mode=ro`). In Python:
  `sqlite3.connect("file:data/data.db?mode=ro", uri=True)`. Generated SQL must never be able to
  write here.
- **`merchants` and `merchant_locations` exist but the brief's table list (`INTERVIEW_BRIEF.md`) omits them.** The
  schema file is the source of truth.
- **Money is in integer cents** (`amount_usd_cents`, `credit_limit_usd_cents`, income/debt
  columns). A rule like "amount > 1000" from a user means dollars → `amount_usd_cents > 100000`.
  56,900 transactions have negative amounts (refunds/reversals).
- **Only ~67% of transactions are labelled.** 382,627 have no `fraud_labels` row — they are
  *unknown*, not legitimate. Precision/recall must join with an inner join (or treat unlabelled
  explicitly), not `LEFT JOIN … COALESCE(is_fraud, 0)`.
- **`fraud_labels.transaction_id` is TEXT, `transactions.id` is INTEGER.** The join
  `f.transaction_id = t.id` works (SQLite affinity converts), but don't compare against string
  literals of the integer id elsewhere without thinking.
- **Booleans are integers 0/1** (`has_chip`, `card_on_dark_web`, `is_fraud`).
- **Dates are text** `YYYY-MM-DD HH:MM:SS`; use SQLite date functions (`strftime`, `date`).
- **No indexes** except the primary keys. Joins on `card_id` / `merchant_id` over 1.16M rows are
  slow, so the app queries an indexed copy, `var/fsm.db`, built by `make setup`
  (`scripts/build_working_db.py`) — never this file.
- **`cards.card_on_dark_web` is 0 for every card** (3,437 of 3,437), so it carries no signal
  here; the schema prompt says so. `has_chip` is 1 for 3,092 cards, 0 for 345.
- A `LEFT JOIN fraud_labels` driven from `transactions` should join on
  `f.transaction_id = CAST(t.id AS TEXT)` so SQLite uses the `transaction_id` PK index; the
  plain `= t.id` form is fine for inner joins (SQLite scans `fraud_labels` and looks up
  `transactions` by rowid).
- Heavy class imbalance (0.17% fraud): evaluate rules by precision, recall and lift, not accuracy.

## Known issues

- `data.db` (~97 MiB) is committed directly; GitHub warns above 50 MiB and rejects files above
  100 MiB, so any growth breaks pushes. Don't commit a modified copy.

## Post-mortems

None yet.
