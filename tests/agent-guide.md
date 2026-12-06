# `tests/` — pytest suite and fixtures

Fast, offline tests (≈1 s): no test reaches the network or the real 1.16M-row database (one
test reads `data/data.db`'s schema read-only via `immutable=1`). Run `make test` (capped at
300 s) or `uv run pytest tests/test_guard.py`.

| File | What |
|---|---|
| `conftest.py` | `fixture_db` (session-scoped hand-seeded DB), `settings` (replay mode, demo directory off), `ctx`; an autouse fixture makes any live Anthropic call fail the test and unsets `ANTHROPIC_API_KEY` |
| `test_guard.py` | Accepts valid SELECTs; rejects writes, multiple statements, PRAGMA/ATTACH/VACUUM, unknown tables/columns, table-valued functions, `load_extension`, injection-shaped input, `sqlite_*` tables, scope-aware CTE exemption (T-49), tokenizer errors; forced LIMIT; output is the rendered tree even with a LIMIT present |
| `test_db.py` | Read-only enforcement (file hash unchanged), `query_only`, time cap on a runaway recursive CTE, row cap, schema prompt identical on fixture and real DB, a path with `? # %` in it |
| `test_config.py` | `Settings` range checks and env parse errors naming the variable; `FSM_LLM_DEMO_FIXTURES` and `replay_dirs` |
| `test_llm.py` | Request shape (adaptive thinking, effort, structured output, cache_control, fallbacks), key stability, record→replay round trip, cost estimate, refusal |
| `test_nl2sql.py` | Replay: happy path, repair after guard rejection, repair after SQLite error, clarification, unanswerable (`missing`, no SQL; default text when null; wins over clarification), SQL sent with a stop flag recorded as an `output` attempt and not run, model that keeps writing (guard holds, 3 attempts), refusal, follow-up with history, repair cap, non-string `sql` repaired, null text fields coerced, summary `replayed` ORed in |
| `test_rules.py` | Hand-checked precision/recall/lift on both windows for two rules, the verdict on both and at its exact thresholds, the "flags nothing" warning (T-64), invalid/leaky/injection rules, `WHERE`/comment normalisation, clauses that try to escape the date window (T-38), one timeout budget, propose happy path, label-leak repair, non-string `where_clause` |
| `test_grounding.py` | Summary figure check (T-65): every demo summary in `fixtures/llm_demo` is grounded; ×100, /100, rounding, dates/years/small counts, question numbers; ungrounded figures listed once in order |
| `test_api.py` | Every endpoint through FastAPI's `TestClient` in replay mode, error codes, CORS; `unanswerable`; replay-mode models (default only); the demo directory read after the test one; startup warm-up (first evaluate hits the cache, missing DB survives), ask base rates, blank question/insight 422, missing DB → structured 503 on every DB route, `/api/replay/questions`, SPA serving + fallback with `/api/*` staying JSON 404 |
| `test_events.py` | Usage log: logger off / field whitelist / write failure never raises / `FSM_EVENTS_PATH`; the API logs each event type (and `/api/events` is strict); `evals.online` metrics on a hand-written event list with known answers, the CLI and the no-events message |
| `test_api_evals.py` | `GET /api/evals/latest`: 404 without runs, newest readable run, `?mode=` filter, no items/paths in the response |
| `test_evals_scorer.py` | Eval scorer on hand-made pairs: tolerance and rounding, ×100 scaling, column assignment, ordering, NULLs, behaviour checks |
| `test_evals_run.py` | Eval suite on the fixture DB: gold shape, guard on every reference and attack, oracle run (100%, DB hash unchanged), `--only`, live refusals (no key, no consent), cost cap, replay without recordings, leakage probes, recommendation rule |
| `test_fixtures_current.py` | Re-authors the test fixtures into a temp dir and checks the committed set matches; rebuilds every demo fixture's request from the current prompts and checks its key, and checks the demo summaries were recorded for the SQL the demo replies produce (no `var/fsm.db` needed); checks the demo starters equal `Composer.tsx` `STARTERS` |
| `fixtures/fixture_db.py` | Builds the fixture DB from `data/schema.sql` + 26 hand-written transactions (refunds, errors, labelled fraud/non-fraud, unlabelled, both sides of the split, boundary timestamps) |
| `fixtures/llm_scenarios.py` | The hand-authored model responses, one scenario per test case |
| `fixtures/demo_scenarios.py` | The keyless demo's hand-authored responses (`DEMO_STARTERS`): starters, follow-up chips, rule hand-offs — see "The demo set" |
| `fixtures/author_llm_fixtures.py` | `make fixtures`: runs every scenario through the real workflow in record mode over a `ScriptedBackend` and writes `fixtures/llm/<key>.json` (`author`), then the demo set on `var/fsm.db` into `fixtures/llm_demo/` (`author_demo`; skipped with a note when the DB is not built) |
| `fixtures/llm/*.json` | Replay fixtures for the tests (generated — never edit by hand) |
| `fixtures/llm_demo/*.json` | Replay fixtures for the keyless demo (generated; read by the API in replay mode, never by tests) |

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
from `FSM_LLM_MODE=record` with a key; they would be marked `"recorded"`. The fixture's `source`
is carried through replay: `LLMResult.hand_authored` → `AskResult`/`RuleProposal.hand_authored` →
the API's `hand_authored` field, which the UI uses to say "hand-authored demo response" and "cost is a
placeholder; time excludes the model" instead of "recorded response".

## The demo set (keyless demo, T-55)

`FSM_LLM_MODE=replay make app` on `var/fsm.db` must leave a reviewer no dead ends on the paths the
UI offers. The test scenarios cannot do that: they are authored on the 26-row fixture DB, and a
summary request carries the result rows, so their summaries never match on the real data. The
demo set is authored **against `var/fsm.db`** and kept apart from the tests:

- `demo_scenarios.py` — each of the three `Composer.tsx` starters with its SQL reply (starters 1
  and 2 reuse the test scenarios' SQL replies, so shared request keys get the same response), a
  summary, the two follow-up chips and the "Create rule from finding" reply.
- `author_demo()` asks each starter, then each chip with the starter as history, then the other
  chip with both as history (the app sends earlier answers' guarded SQL), then proposes a rule
  from the starter's summary with its SQL as `context_sql` — exactly the requests the UI sends.
  It asserts every answer is `ok` with a summary and every proposal `ok`. A file whose key is also
  in `fixtures/llm/` must have the same response and is not duplicated.
- All files are `"source": "hand-authored"`. SQL was hand-written and run on `var/fsm.db`; each
  summary uses only numbers its query returns (check by running the SQL).
- Tests never depend on `var/fsm.db`: `conftest.settings` turns the demo directory off, and the
  currency check rebuilds the requests from the prompts instead of re-running the queries.
- **Changing a starter, a chip label, a prompt or the data means `make fixtures` with
  `var/fsm.db` built**, and re-checking the summaries' numbers against the new rows. So does
  editing an SQL reply the demo reuses from `llm_scenarios.py` (`happy`, `repair_guard`): replay
  answers that request from `fixtures/llm`, so the demo's recorded summary no longer matches.
  `test_demo_summaries_match_the_demo_sql` catches it without the real database.
- Not covered (they show "Replay · not recorded"): a third chip in a row, the same chip twice,
  any typed question, changing an assumption, a rule from a follow-up answer.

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

- **A scripted rule must have signal on the real DB, not just the fixture DB** (T-62). The demo
  "ok" proposal filtered on `cards.card_on_dark_web = 1`, which is 0 for every real card, so it
  flagged nothing in the keyless demo. The scenario now uses `LARGE_CHIP` (chip, over $500: about
  2.1% / 2.4% fraud vs a 0.18% base on `var/fsm.db`); `DARK_WEB_ONLINE` stays only as a
  sub-query scoring case on the fixture DB. Check any new rule scenario with SQL on `var/fsm.db`.
