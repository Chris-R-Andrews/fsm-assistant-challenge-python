# `tests/` — pytest suite and fixtures

Fast, offline tests (≈1 s): no test reaches the network or the real 1.16M-row database (one
test reads `data/data.db`'s schema read-only via `immutable=1`). Run `make test` (capped at
300 s) or `uv run pytest tests/test_guard.py`.

| File | What |
|---|---|
| `conftest.py` | `fixture_db` (session-scoped hand-seeded DB), `settings` (replay mode), `ctx`; an autouse fixture makes any live Anthropic call fail the test and unsets `ANTHROPIC_API_KEY` |
| `test_guard.py` | Accepts valid SELECTs; rejects writes, multiple statements, PRAGMA/ATTACH/VACUUM, unknown tables/columns, table-valued functions, `load_extension`, injection-shaped input, `sqlite_*` tables, scope-aware CTE exemption (T-49), tokenizer errors; forced LIMIT; output is the rendered tree even with a LIMIT present |
| `test_db.py` | Read-only enforcement (file hash unchanged), `query_only`, time cap on a runaway recursive CTE, row cap, schema prompt identical on fixture and real DB, a path with `? # %` in it |
| `test_config.py` | `Settings` range checks and env parse errors naming the variable |
| `test_llm.py` | Request shape (adaptive thinking, effort, structured output, cache_control, fallbacks), key stability, record→replay round trip, cost estimate, refusal |
| `test_nl2sql.py` | Replay: happy path, repair after guard rejection, repair after SQLite error, clarification, model that keeps writing (guard holds, 3 attempts), refusal, follow-up with history, repair cap, non-string `sql` repaired, null text fields coerced, summary `replayed` ORed in |
| `test_rules.py` | Hand-checked precision/recall/lift on both windows for two rules, invalid/leaky/injection rules, `WHERE`/comment normalisation, clauses that try to escape the date window (T-38), one timeout budget, propose happy path, label-leak repair, non-string `where_clause` |
| `test_api.py` | Every endpoint through FastAPI's `TestClient` in replay mode, error codes, CORS; startup warm-up (first evaluate hits the cache, missing DB survives), ask base rates, blank question/insight 422, missing DB → structured 503 on every DB route, `/api/replay/questions`, SPA serving + fallback with `/api/*` staying JSON 404 |
| `test_events.py` | Usage log: logger off / field whitelist / write failure never raises / `FSM_EVENTS_PATH`; the API logs each event type (and `/api/events` is strict); `evals.online` metrics on a hand-written event list with known answers, the CLI and the no-events message |
| `test_api_evals.py` | `GET /api/evals/latest`: 404 without runs, newest readable run, `?mode=` filter, no items/paths in the response |
| `test_evals_scorer.py` | Eval scorer on hand-made pairs: tolerance and rounding, ×100 scaling, column assignment, ordering, NULLs, behaviour checks |
| `test_evals_run.py` | Eval suite on the fixture DB: gold shape, guard on every reference and attack, oracle run (100%, DB hash unchanged), `--only`, live refusals (no key, no consent), cost cap, replay without recordings, leakage probes, recommendation rule |
| `test_fixtures_current.py` | Re-authors the LLM fixtures into a temp dir and checks the committed set matches |
| `fixtures/fixture_db.py` | Builds the fixture DB from `data/schema.sql` + 26 hand-written transactions (refunds, errors, labelled fraud/non-fraud, unlabelled, both sides of the split, boundary timestamps) |
| `fixtures/llm_scenarios.py` | The hand-authored model responses, one scenario per test case |
| `fixtures/author_llm_fixtures.py` | `make fixtures`: runs every scenario through the real workflow in record mode over a `ScriptedBackend` and writes `fixtures/llm/<key>.json` |
| `fixtures/llm/*.json` | Replay fixtures (generated — never edit by hand) |

## Replay fixture format

One JSON file per request, named by `request_key(params)` (first 20 hex chars of SHA-256 over
the canonical JSON of the full request body, model included):

```json
{"key": "…", "source": "hand-authored" | "recorded",
 "request": { …exact Messages API body… },
 "response": {"model", "stop_reason", "stop_details": {"category", "explanation"} | null,
              "text", "usage": {input_tokens, output_tokens, cache_creation_input_tokens,
                                cache_read_input_tokens}, "request_id"?}}
```

**Every fixture in this directory is hand-authored** (`"source": "hand-authored"`): there was
no API key when they were made (TODO T-25). The responses are plausible model outputs and the
usage numbers are placeholders — they test the workflow, not the model. Real recordings come
from `FSM_LLM_MODE=record` with a key; they would be marked `"recorded"`.

## Things to know before editing

- **Expected rule scores are derived by hand** in `test_rules.py`'s docstring from the
  `TRANSACTIONS` table. Change a fixture row → re-derive them.
- **Prompt changes invalidate fixtures.** After editing `prompts.py`, the schema notes, or the
  request shape, run `make fixtures` and commit the new JSON; `test_fixtures_current.py` fails
  otherwise. The authoring script deletes old files first.
- A new workflow outcome (new status, new error path) needs a scenario here in the same commit
  (global rule 6).
- `tests/__init__.py` and `tests/fixtures/__init__.py` exist so tests can import
  `tests.fixtures.*`; pytest runs from the repo root.

## Known issues

None yet.

## Post-mortems

None yet.
