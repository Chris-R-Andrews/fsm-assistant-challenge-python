# `src/fsm_assistant/` — the core package

Everything the assistant does, with **no web framework**: schema context, SQL guard, read-only
executor, the Claude client, the NL→SQL workflow and rule scoring. The API (`api/`), the tests and
the future eval suite all call this package; nothing here imports from `api/`.

| File | What |
|---|---|
| `config.py` | `Settings` (frozen dataclass). `Settings.from_env()` reads `FSM_*` env vars and the git-ignored `.env`; tests build `Settings(...)` directly |
| `db.py` | `connect_ro()` (`file:…?mode=ro` URI + `PRAGMA query_only=ON`), `execute()` with a wall-clock cap (`set_progress_handler`) and a row cap (`fetchmany(max+1)` → `truncated`) |
| `schema.py` | Introspects the DB into `Schema` (tables, columns, CHECK-constraint value domains, allowlist) and renders the prompt text; holds `TABLE_NOTES` / `COLUMN_NOTES` and the time-split windows |
| `guard.py` | `check_sql()` — sqlglot (SQLite): one statement, SELECT/set-op only, no write/PRAGMA/ATTACH/Command nodes anywhere, denied functions, table allowlist (+ CTE names), column resolution via `qualify(validate_qualify_columns=True)`, forced `LIMIT` |
| `llm.py` | `LLMClient` (modes `live` / `replay` / `record`), `AnthropicBackend`, `ScriptedBackend` (fixture authoring), `request_key()`, price table `MODELS`, `estimate_cost()`, `Usage` |
| `prompts.py` | All prompt text and JSON output schemas (SQL, summary, rule) |
| `context.py` | `Context`: settings + LLM client + cached schema; `connect()` opens a fresh read-only connection |
| `nl2sql.py` | `recorded_questions(dir)` (questions with a replay recording, parsed from the recorded requests), `ask()` — generate → guard → execute → ≤2 repairs → optional summary; returns `AskResult` (never raises for model/SQL failures; `status` says what happened) |
| `rules.py` | `validate_rule()`, `evaluate_rule()` (discovery vs holdout scores), `propose_rule()` (LLM drafts a WHERE clause, validated with repairs, then scored) |

## How a question flows

1. `nl2sql.ask` builds one user message (recent history + question + any failed attempts with
   their errors) under a **fixed system prompt** (`prompts.SQL_INSTRUCTIONS` + schema text).
2. `LLMClient.call` sends: adaptive thinking, `output_config.effort` (default `medium`), JSON-schema
   structured output, `cache_control` on the system block, and for Sonnet/Opus 5.5
   `fallbacks: "default"` + beta `server-side-fallback-2026-07-01`. `stop_reason == "refusal"`
   becomes `status="refused"` with the category.
3. The SQL goes through `guard.check_sql`, then `db.execute` on a fresh read-only connection.
4. A guard rejection, SQLite error, timeout or non-JSON output is fed back for a repair; after
   `1 + max_repairs` attempts the result is `status="failed"` with every attempt listed.
5. On success a second, low-effort call summarises the first 30 rows. If it fails (or has no
   recording in replay mode) the answer stands with `summary=None`.

## Rule scoring

`evaluate_rule` wraps the clause as `SELECT transactions.id FROM transactions WHERE (<clause>)`,
runs it through the guard, then checks the wrapper survived (still a single SELECT from
`transactions`, no ORDER/LIMIT/JOIN smuggled in) and that `fraud_labels` is not referenced (label
leakage — a deployed rule can't see labels). Scores per window use a `LEFT JOIN fraud_labels` so
unlabelled alerts are **counted but excluded** from precision; recall and base rate use labelled
rows only. Window totals are cached per DB file version (`_TOTALS_CACHE`); the API warms them at startup
(`warm_window_totals`, T-27), otherwise the first rule pays ~1.4 s. `base_rates(ctx)` gives the overall
labelled fraud rate (`_OVERALL_CACHE`, over all of `fraud_labels`) plus the two window rates, all
fractions; `ask()` puts them on `AskResult` (`base_rate`, `discovery_base_rate`, `holdout_base_rate`)
when the answer is `ok`. Warnings flag < 30
labelled alerts, > 50% unlabelled alerts, and holdout precision under half of discovery.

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
  Use `args.get("from_") or args.get("from")` (see `rules.validate_rule`).
- **The fraud_labels join.** `f.transaction_id = t.id` (TEXT vs INTEGER) works and SQLite plans
  it well for an inner join; for a `LEFT JOIN` driven from transactions use
  `f.transaction_id = CAST(t.id AS TEXT)` so the PK index on `transaction_id` is used.
- Haiku 5.5 has no server-side refusal fallback; `FALLBACK_MODELS` excludes it.
- Prices in `MODELS` are list prices from the claude-api skill (cached 2026-11-03); Haiku 5.5
  cache read/write prices are derived (0.1× / 1.25× input). Costs are estimates.
- Endpoint-free: keep FastAPI, Starlette and Pydantic request models out of this package.

## Known issues

- Live mode has never run against the real API on this machine (no key — TODO T-25). The request
  shape follows the claude-api skill; the first live run should confirm structured outputs +
  `fallbacks` + adaptive thinking are accepted together and that the system prefix is long
  enough to cache (`usage.cache_read_input_tokens` > 0 on the second call). The SQL system
  prompt is ~4.6k characters (~1.2k tokens); the minimum cacheable prefix on the 5.5 models is
  512 tokens per the claude-api skill, so it should cache.
- Summaries replayed from fixtures only match the fixture DB; on the real DB in replay mode the
  SQL replays but `summary` is `None`.

## Post-mortems

None yet.
