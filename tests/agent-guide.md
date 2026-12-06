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
| `test_nl2sql.py` | Replay: happy path, repair after guard rejection, repair after SQLite error, clarification, explained (`explain_only`: no SQL; stop-flag SQL recorded not run; empty text retried), unanswerable (`missing`, no SQL; default text when null; wins over clarification), SQL sent with a stop flag recorded as an `output` attempt and not run, model that keeps writing (guard holds, 3 attempts), refusal, follow-up with history, repair cap, non-string `sql` repaired, null text fields coerced, summary `replayed` ORed in |
| `test_rules.py` | Hand-checked precision/recall/lift on both windows for two rules, the verdict on both and at its exact thresholds, the "flags nothing" warning (T-64), invalid/leaky/injection rules, `WHERE`/comment normalisation, clauses that try to escape the date window (T-38), one timeout budget, propose happy path, label-leak repair, non-string `where_clause` |
| `test_grounding.py` | Summary figure check (T-65): every demo summary in `fixtures/llm_demo` is grounded; ×100, /100, rounding, dates/years/small counts, question numbers; ungrounded figures listed once in order |
| `test_api.py` | Every endpoint through FastAPI's `TestClient` in replay mode, error codes, CORS; `unanswerable`; replay-mode models (default only); the demo directory read after the test one; startup warm-up (first evaluate hits the cache, missing DB survives), ask base rates, blank question/insight 422, missing DB → structured 503 on every DB route, `/api/replay/questions`, SPA serving + fallback with `/api/*` staying JSON 404 |
| `test_events.py` | Usage log: logger off / field whitelist / write failure never raises / `FSM_EVENTS_PATH`; the API logs each event type (and `/api/events` is strict); `evals.online` metrics on a hand-written event list with known answers, the CLI and the no-events message |
| `test_api_evals.py` | `GET /api/evals/latest`: 404 without runs, newest readable run, `?mode=` filter, no items/paths in the response |
| `test_evals_scorer.py` | Eval scorer on hand-made pairs: tolerance and rounding, ×100 scaling, column assignment, ordering, NULLs, behaviour checks |
| `test_evals_run.py` | Eval suite on the fixture DB: gold shape, guard on every reference and attack, oracle run (100%, DB hash unchanged), `--only`, live refusals (no key, no consent), cost cap, replay without recordings, leakage probes, recommendation rule |
| `test_fixtures_current.py` | Re-authors the test fixtures into a temp dir and checks the committed set matches; rebuilds every demo fixture's request from the current prompts and checks its key, and that each is `recorded` (no `var/fsm.db` or key needed); checks the recorder's starters equal `Composer.tsx` `STARTERS` |
| `fixtures/fixture_db.py` | Builds the fixture DB from `data/schema.sql` + 26 hand-written transactions (refunds, errors, labelled fraud/non-fraud, unlabelled, both sides of the split, boundary timestamps) |
| `fixtures/llm_scenarios.py` | The hand-authored model responses, one scenario per test case |
| `fixtures/record_demo.py` | `make record-demo`: records the keyless demo set from the real model (needs the key) — see "The demo set" |
| `fixtures/author_llm_fixtures.py` | `make fixtures`: runs every scenario through the real workflow in record mode over a `ScriptedBackend` and writes `fixtures/llm/<key>.json` (`author`) |
| `fixtures/llm/*.json` | Replay fixtures for the tests (generated — never edit by hand) |
| `fixtures/llm_demo/*.json` | Replay fixtures for the keyless demo (recorded from Sonnet 5.5; read by the API in replay mode, first in `replay_dirs`; only the currency and grounding tests read them) |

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

**The test fixtures (`fixtures/llm/`) are hand-authored** (`"source": "hand-authored"`), on
purpose: each scenario scripts a behaviour a test needs (a guard rejection, a repair, a refusal)
that a real model would not reliably reproduce. The usage numbers are placeholders — they test
the workflow, not the model. **The demo set (`fixtures/llm_demo/`) is recorded** from the real
model (`"source": "recorded"`). The fixture's `source`
is carried through replay: `LLMResult.hand_authored` → `AskResult`/`RuleProposal.hand_authored` →
the API's `hand_authored` field, which the UI uses to say "hand-authored demo response" and "cost is a
placeholder; time excludes the model" instead of "recorded response".

## The demo set (keyless demo, T-55; recorded 2026-12-06)

`FSM_LLM_MODE=replay make app` on `var/fsm.db` must leave a reviewer no dead ends on the paths the
UI offers. The test scenarios cannot do that: they are authored on the 26-row fixture DB, and a
summary request carries the result rows, so their summaries never match on the real data.

- `record_demo.py` (`make record-demo`, needs the key, about $0.25 on Sonnet) drives the app's own
  flows on `var/fsm.db` in record mode: each `Composer.tsx` starter; each chip with the starter as
  history; the other chip after it; *Create rule from finding* on the starter and on each first
  follow-up (the answer's summary as the insight, its SQL as `context_sql`); the README's
  behaviour questions; two rule insights. The requests are exactly what the UI sends.
- It writes each recording as it arrives and (`LLMClient.reuse_recordings`) replays what is
  already recorded, so a cut-short run resumes; hand-authored files are always removed first
  (their keys would be reused); `--fresh` removes everything.
- The responses are the model's own: some are not what a scripted demo would show (the rule
  hand-off from the transaction-type counts asks what pattern to target; *Delete all the refunds*
  is declined as unanswerable). That is the honest demo. The malware refusal is never sent to the
  API: it stays hand-authored in `fixtures/llm/`.
- `test_grounding` checks the recorded summaries: 11 of 14 use only result figures; the rest state
  derived totals or ratios, which the figure check flags by design.
- Tests never depend on `var/fsm.db` or a key: `conftest.settings` turns the demo directory off,
  and the currency check rebuilds the requests from the prompts instead of re-running them.
- **Changing a starter, a chip label, a prompt or the schema text means `make record-demo
  ARGS=--fresh`** (ask the user first: it spends money), or `test_fixtures_current` fails.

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
