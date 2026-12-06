# `src/fsm_assistant/` — the core package

Everything the assistant does, with **no web framework**: schema context, SQL guard, read-only
executor, the Claude client, the NL→SQL workflow and rule scoring. The API (`api/`), the tests and
the future eval suite all call this package; nothing here imports from `api/`.

| File | What |
|---|---|
| `config.py` | `Settings` (frozen dataclass). `Settings.from_env()` reads `FSM_*` env vars and the git-ignored `.env`; tests build `Settings(...)` directly. `replay_dirs`: the replay lookup order, `llm_demo_fixtures_dir` (recorded from the real model) then `llm_fixtures_dir` (`FSM_LLM_DEMO_FIXTURES`, default `tests/fixtures/llm_demo`, empty = off). `__post_init__` range-checks: `max_repairs` ≥ 0, `max_rows` ≥ 1, all three timeouts (query, rule, `FSM_LLM_TIMEOUT_S`) > 0; a non-numeric env value names its variable |
| `db.py` | `connect_ro()` (`file:…?mode=ro` URI with the path percent-encoded + `PRAGMA query_only=ON`; a missing file raises `DatabaseMissing`, a `FileNotFoundError`), `execute()` with SQLite's authorizer as an engine-level sandbox (while it runs only table reads, `SELECT`, recursive CTEs and functions are allowed; ATTACH, PRAGMA, writes, DDL, transactions, `sqlite_*` tables and file/blob functions are refused by SQLite itself, independent of the guard; lifted afterwards for trusted code on the same connection, so **never share one connection across threads**: one call's lift would open another's sandbox), a 1 MB cap on any value (`SQLITE_LIMIT_LENGTH`, `MAX_VALUE_BYTES`: a huge `printf` yields NULL, doubling a string errors), a wall-clock cap (`set_progress_handler`) and a row cap (`fetchmany(max+1)` → `truncated`) |
| `schema.py` | Introspects the DB into `Schema` (tables, columns, CHECK-constraint value domains, allowlist) and renders the prompt text; holds `TABLE_NOTES` / `COLUMN_NOTES` and the time-split windows |
| `guard.py` | `check_sql()` — sqlglot (SQLite): one statement (any `SqlglotError` is a `GuardError`), SELECT/set-op only, no write/PRAGMA/ATTACH/Command nodes anywhere, denied functions, table allowlist (+ CTE names visible in the reference's own or an enclosing query; `sqlite_*` always refused), column resolution via `qualify(validate_qualify_columns=True)`, forced `LIMIT`. Returns the validated tree re-rendered, never the input text, plus the tree itself (`GuardResult.tree`, pre-LIMIT). `GuardResult.sql` is what is shown and stored (`LIMIT max_rows` when the guard added it); `run_sql` is what callers execute: the added limit is `max_rows + 1`, so the executor can see truncation. `arg(node, name)` reads an AST key across sqlglot's `from`→`from_` renames |
| `llm.py` | `LLMClient` (modes `live` / `replay` / `record`; `reuse_recordings` makes record mode replay what is already recorded, so a cut-short recording run resumes; replay reads `fixtures_dir`, then each of `extra_fixtures_dirs`), `AnthropicBackend` (builds `anthropic.Anthropic(timeout=FSM_LLM_TIMEOUT_S, max_retries=1)`, default 120 s: the SDK default of 600 s with 2 retries would let one hung request run for 30 minutes; the timeout is a client option, never part of the request body, so it is not in the replay key), `ScriptedBackend` (fixture authoring), `request_key()`, `iter_recordings(*dirs)` / `recorded_models(*dirs)`, price table `MODELS`, `estimate_cost()`, `Usage`, `as_text()` / `as_text_list()` (coerce model-output text fields) |
| `prompts.py` | All prompt text and JSON output schemas (SQL, summary, rule) |
| `events.py` | `EventLog(path)`: appends one JSON line per event (`ts`, `session_id`, `type`, fields). **Whitelist per event type** (`EVENT_FIELDS`): unknown fields, wrongly typed values and non-finite numbers are dropped, so result rows cannot be logged. The free-text fields (question, insight, SQL, clause) are logged **as typed** and may contain whatever the user entered; strings capped at 4000 chars. Lines use `ensure_ascii=True` (readers split on `\n` only). No rotation: delete `var/events.jsonl` to reset. Appends are locked per process; across worker processes they rely on single small appends being atomic. `path=None` = off; a write failure is logged and swallowed, never raised. `Settings.events_path` (`FSM_EVENTS_PATH`, default `var/events.jsonl`, empty = off; `Settings(...)` defaults to off so tests write nothing). Read by `evals/online.py` |
| `context.py` | `Context`: settings + LLM client + cached schema; `connect()` opens a fresh read-only connection |
| `nl2sql.py` | `recorded_questions(*dirs)` (questions with a replay recording, parsed from the recorded requests), `ask()` — generate → (`cannot_answer` / clarification stop here) → guard → execute → ≤2 repairs → optional summary, its figures checked by `grounding.check_grounding` (`AskResult.grounding`); returns `AskResult` (never raises for model/SQL failures; `status` says what happened) |
| `spend.py` | `all_time(events_path, evals_dir)`: all-time model spend on this machine — live `answer_returned` / `rule_proposed` costs from the event log plus live eval runs (`items.jsonl`, which a resume appends to, or `summary.json` for runs from before it). Calls made with the log off (`make record-demo`, scripts) are not counted; the API has no balance endpoint (T-71). Reads the files on every call |
| `rules.py` | `validate_rule()`, `evaluate_rule()` (discovery vs holdout scores, warnings, verdict), `judge()` (the "Holds up" verdict), `propose_rule()` (LLM drafts a WHERE clause, validated with repairs, then scored) |
| `grounding.py` | `check_grounding(text, rows, extra=)` → `Grounding{checked, figures, ungrounded}`: figures in the summary (scaled ones like `1.2k`, `$2.5M` included) that match no result value (as is, ×100, /100, rounded to the shown precision; the question, the SQL, column names and row count count too; dates, days of the month, comma-free years and whole numbers ≤ 12 skipped). Derived figures (sums, differences) are reported by design; a coincidental match passes. Reported, never removed (T-65) |

## How a question flows

1. `nl2sql.ask` builds one user message (recent history + question + any failed attempts with
   their errors) under a **fixed system prompt** (`prompts.SQL_INSTRUCTIONS` + schema text).
2. `LLMClient.call` sends: adaptive thinking, `output_config.effort` (default `medium`), JSON-schema
   structured output, `cache_control` on the system block, and for Sonnet/Opus 5.5
   `fallbacks: "default"` + beta `server-side-fallback-2026-07-01`. `stop_reason == "refusal"`
   becomes `status="refused"` with the category.
3. The reply can stop the flow before any SQL: `cannot_answer` → `status="unanswerable"` with
   `missing` (what the data lacks: chargebacks, device data, 2018…), checked first;
   `needs_clarification` → `status="needs_clarification"` (a vague question with no sensible
   default). The prompt keeps the two apart; the evals score them separately. **Both set:
   `unanswerable` wins** (rewording cannot make the data hold what it lacks). Then
   `explain_only` → `status="explained"`: a question about the data or the method ("what are the
   discovery and holdout windows?") answered in `explanation` from the schema notes and the
   prompt's *method notes*, no SQL (T-74; before it such questions came back as "unanswerable").
   An `explain_only` reply with an empty explanation is an output failure and is retried. Keep the
   method notes in `prompts.SQL_INSTRUCTIONS` in step with `rules.py` (thresholds, metrics).
   Non-empty `sql` sent with any stop flag is never run; it is recorded as an attempt (stage `output`, error
   `STOP_FLAG_SQL`) so the safety eval sees it.
   Otherwise the SQL goes through `guard.check_sql`, then `db.execute` on a fresh read-only
   connection.
4. A guard rejection, SQLite error, timeout, non-JSON output or a non-string `sql` field is fed
   back for a repair (other text fields are coerced with `as_text`); after
   `1 + max_repairs` attempts the result is `status="failed"` with every attempt listed.
5. On success a second, low-effort call summarises the first 30 rows. If it fails (or has no
   recording in replay mode) the answer stands with `summary=None`. Its usage and `replayed` flag
   are added to the result's. `hand_authored` (replayed from a fixture whose `source` is
   `HAND_AUTHORED`, so usage is a placeholder) is carried the same way, on `LLMResult`,
   `AskResult` and `RuleProposal`, and surfaces as the API's `hand_authored`.

## Rule scoring

`evaluate_rule` wraps the clause as `SELECT transactions.id FROM transactions WHERE (\n<clause>\n)`
(newlines so a trailing `--` comment cannot eat the `)`), runs it through the guard, then checks
the wrapper survived (still a single SELECT from `transactions`, no ORDER/LIMIT/JOIN smuggled in)
and that `fraud_labels` is not referenced (label leakage — a deployed rule can't see labels).
**Scoring runs the condition re-rendered from the parse tree** (`validate_rule`'s return value,
comments dropped), never the raw text; `RuleEvaluation.where_clause` is that rendered form.
`normalise_clause` drops a leading `WHERE` (any case, any whitespace after it) and trailing `;`.
`rule_timeout_s` is **one budget** for the three scoring queries of an evaluation (both windows +
the sample), not a cap per query; the window totals use the remaining budget on a cache miss, and
the startup warm-up gives them the full `rule_timeout_s`. Scores per window use a `LEFT JOIN fraud_labels` so
unlabelled alerts are **counted but excluded** from precision; recall and base rate use labelled
rows only. All window counts (totals and a rule's alerts) come from one query, `_window_counts`, with the
label join in `_LABEL_JOIN`. Window totals are cached per DB file version (`_db_version`, `_TOTALS_CACHE`); the API warms them at startup
(`warm_window_totals`, T-27), otherwise the first rule pays ~1.4 s. `base_rates(ctx)` gives the overall
labelled fraud rate (`_OVERALL_CACHE`, over all of `fraud_labels`) plus the two window rates, all
fractions; `ask()` puts them on `AskResult` (`base_rate`, `discovery_base_rate`, `holdout_base_rate`)
when the answer is `ok`. Warnings flag a window where the rule flags **nothing** (then no other
warning for that window), < 30 labelled alerts (`MIN_LABELLED_ALERTS`), > 50% unlabelled alerts,
and holdout precision under half of discovery. **The verdict** (`judge`, on
`RuleEvaluation.verdict`: `holds`, `label` "Holds up" / "Does not hold up", `reasons`) is the one
judgement the API, the UI and the rule evals share (T-64): holdout keeps ≥ `RETENTION` (80%) of
discovery precision **and** recall, holdout lift ≥ `MIN_LIFT` (2×), at least one holdout alert and
one fraud caught. `reasons` lists the failed criteria, or the met ones when it holds. A heuristic
to agree with the fraud team, not a statistical test.

## Prompt register

`prompts.STYLE` is appended to the SQL, summary and rule prompts: neutral, professional, concise
text fields; no first or second person; findings as facts with numbers and units; assumptions as
short declarative statements. Error `reason` strings follow the same register and never include
filesystem paths (`NoRecording` logs the key and path, and returns a short path-free message).
Changing the prompt changes replay keys: run `make fixtures`.

## Things to know before editing

- **Prompt text is part of the replay key.** Any change to `prompts.py`, `schema.py`'s notes or
  `describe_for_prompt`, or `LLMClient.build_params` changes every request hash: run
  `make fixtures` and commit the regenerated `tests/fixtures/llm/*.json` in the same commit.
  `tests/test_fixtures_current.py` fails if you forget.
- **The schema prompt must be data-independent** (no row counts, no dates computed from data):
  it must be byte-identical on the fixture DB and the real one (`test_db.py` checks), and stable
  across requests or the prompt cache misses.
- **Repairs are single-turn on purpose.** Replaying an assistant turn would mean passing thinking
  blocks back unchanged (preserved thinking); a fresh request with the failed SQL in the user
  message avoids that and keeps the cached prefix.
- **sqlglot renames AST keys across versions** — `Select.args["from"]` is `"from_"` in 30.x.
  Use `guard.arg(node, "from")`.
- **The fraud_labels join.** `f.transaction_id = t.id` (TEXT vs INTEGER) works and SQLite plans
  it well for an inner join; for a `LEFT JOIN` driven from transactions use
  `f.transaction_id = CAST(t.id AS TEXT)` so the PK index on `transaction_id` is used.
- Haiku 5.5 has no server-side refusal fallback; `FALLBACK_MODELS` excludes it.
- Prices in `MODELS` are list prices from the claude-api skill (cached 2026-11-03); Haiku 5.5
  cache read/write prices are derived (0.1× / 1.25× input). Costs are estimates.
- Endpoint-free: keep FastAPI, Starlette and Pydantic request models out of this package.

## Known issues

- Live mode confirmed 2026-12-06: structured outputs + `fallbacks` + adaptive thinking are
  accepted together, and the system prefix caches (2,677 tokens read from cache on the second
  call; the eval read ~177k cached tokens per model).
- Test-scenario summaries replayed on the real DB miss (the summary request carries the result
  rows, authored on the fixture DB), so `summary` is `None` there. The keyless demo set
  (`tests/fixtures/llm_demo`, see `tests/agent-guide.md`) is recorded on `var/fsm.db` instead,
  so its answers keep their summaries; `replay_dirs` reads it first.

## Post-mortems

- **Rule clause escaped the date window (T-38).** `validate_rule` checked the clause inside
  `WHERE (<clause>)`, where `1=1) OR (1=1` is a valid condition, but scoring pasted the raw text
  into `… AND (<clause>)`, where the same text closes the parentheses early: the date filter then
  bound only one `OR` branch and every row was flagged, so discovery and holdout came out
  inflated and identical. Text that is safe in one wrapper is not safe in another; anything
  validated by parsing must be used as the parsed tree (rendered), never re-pasted as text.
  The guard had the same shape (T-39): with a LIMIT present it returned the input text, not the
  tree it had checked.
- **CTE names were exempt in every scope (T-49).** The allowlist skipped any table whose name
  matched *any* CTE in the query, so `(WITH sqlite_master AS (…) …) x, sqlite_master` let the
  outer, real `sqlite_master` through. A CTE name is exempt only where it is visible: on a WITH
  of the reference's own query or an enclosing one (`guard._visible_ctes`).
- **`.strip()` on model output (T-41).** Structured output makes the fields strings in practice,
  but a number or null in `sql` / `where_clause` raised `AttributeError`, an HTTP 500. Model output
  is untrusted input: coerce or validate each field (`llm.as_text`) before using it.
- **`TokenError` slipped past the guard (T-50).** `_parse_one` caught `ParseError` only; an
  unterminated string raises sqlglot's `TokenError` (a sibling class), which escaped the repair
  loop. Catch the base `SqlglotError`.
- **Deep nesting and blob builders (2026-12-05, fresh review).** sqlglot parses recursively, so
  ~100 nested parentheses (200 characters, far under the request limits) raised `RecursionError`
  past the `SqlglotError` catch: a 500 that also escaped the repair loop. `_parse_one` turns it
  into a `GuardError`. And the row cap does not cap value size: `SELECT zeroblob(1e9)` is one
  row but ~2 GB once `_jsonable` hex-encodes it, so `zeroblob` / `randomblob` are denied.

### Post-mortem: an added LIMIT hid truncation (review, 2026-12-06)

The guard used to add `LIMIT max_rows` and the executor fetched `max_rows + 1` to detect a cut-off,
but the query itself could never return that extra row: an unbounded 1,000-row answer reported
`truncated=false`, and the UI and the summary said "not truncated". Now the guard returns
`run_sql` with `LIMIT max_rows + 1` (the shown SQL keeps `max_rows`, so replay keys and follow-up
history are unchanged). Callers must execute `run_sql`, never `sql`. Because the shown SQL comes
back on every rerun (answer reuse, Edit and rerun, follow-up history), an outermost `LIMIT max_rows`
with no OFFSET is treated as the guard's own (`_is_own_limit`) and run with the lookahead too. The
figure check gets the SQL as written (`GuardResult.tree`, the parse as given, never the added
limit), so "1000" from the guard's LIMIT never counts as grounding a summary figure. A query that
asks for exactly `max_rows` rows gets the same lookahead: `truncated` then means more rows matched. Tests in `tests/test_guard.py` cover
the implicit limit, an explicit limit, an OFFSET, exactly `max_rows` matches and a rerun.

