# `src/fsm_assistant/api/` — the HTTP layer (FastAPI)

A thin adapter over the core package: validate the request (Pydantic), call the core, map core
errors to HTTP. No business logic lives here. The React app is built against these shapes.

| File | What |
|---|---|
| `app.py` | `create_app(settings=None, context=None, frontend_dist=None)` factory, every route, the startup warm-up (lifespan) and the SPA serving; module attribute `app` is built lazily from the environment for `uvicorn fsm_assistant.api.app:app` |
| `evals.py` | `evals_router()`: `GET /api/evals/latest` — reads eval results JSON only (the `evals` package imports this one, never the reverse); registered before the SPA catch-all |
| `models.py` | Pydantic request/response models — the HTTP contract |

Run: `make api` (uvicorn `--reload` on :8000), or `make app` (builds the frontend, then serves it and
the API together on :8000; `PORT=` overrides). CORS allows the Vite dev server
(`http://localhost:5173`, `http://127.0.0.1:5173`). `TrustedHostMiddleware` answers only the Host
headers in `Settings.allowed_hosts` (`localhost`, `127.0.0.1`, `[::1]`; tests add `testserver`):
a web page that rebinds its own domain to 127.0.0.1 (DNS rebinding) is refused with 400. Every
input is size-capped, history turns included (2000-char question, 20000-char SQL), since history
goes to the model. `/api/health` returns the database file name and a short error, never a local
path.

## Endpoints

| Method + path | Body → response | Errors |
|---|---|---|
| `GET /api/health` | → `{status: ok\|degraded, db_path, db_ok, db_error, llm_mode, model}` | never fails; `degraded` when the DB is missing |
| `GET /api/schema` | → `{tables: [{name, note, columns: [{name, type, note, values[]}]}], windows: {discovery, holdout: {start, end_exclusive}}}` | |
| `GET /api/models` | → `{default, models: [{id, label, input_per_mtok, output_per_mtok, default}]}`; in replay mode only the models with a recording in `Settings.replay_dirs` (`llm.recorded_models`, read once at startup), or all of them if none has one | |
| `GET /api/evals/latest?mode=` | → `{run_dir, run, summary}` of the newest `evals/results/*/summary.json` of one mode (`oracle`/`live`/`replay`), or with no mode the newest **live** run, falling back to the newest of any mode (a later free oracle run must not hide the model comparison); `run.db_path` and `run.out` are left out (no local paths). Directory: `FSM_EVALS_DIR` or `evals/results/` | 404 `no_eval_results` |
| `GET /api/spend` | → `{total_usd, app_usd, app_calls, evals_usd, eval_runs, since}` from `spend.all_time` (event log + live eval runs under `FSM_EVALS_DIR`); no paths | |
| `GET /api/replay/questions` | → `{questions: [str]}` — replay mode: questions with a recorded answer in any of `Settings.replay_dirs` (refusals, clarifications, unanswerable replies, explanations and non-SELECT recordings left out); `[]` in other modes | |
| `POST /api/ask` | `{question, model?, history?: [{question, sql?}], summarize?=true}` → `AskOut` | 400 `unknown_model`; 404 `no_recording` (replay mode); 503 `llm_unavailable` |
| `POST /api/query` | `{sql, from_sql?}` (`from_sql` = the answer's SQL being edited; logged as `sql_edited`, not run) → `{sql, columns, rows, row_count, truncated, limit_added, query_ms}` — hand-edited SQL through the same guard; it runs the guard's `run_sql` (one lookahead row when the guard adds, or finds its own, `LIMIT max_rows`), so `truncated` means more rows matched than were returned | 400 `guard_rejected` / `sqlite_error`; 408 `timeout` |
| `POST /api/events` | `{type: "rule_saved", where_clause, status, precision?, recall?, alerts?}` → 204. Browser-reported usage event (the rule book is in localStorage); `extra=forbid` and a single allowed `type`, so nothing else can be logged | 422 on any unknown field/type |
| `POST /api/rules/evaluate` | `{where_clause}` → `RuleEvaluationOut` | 400 `invalid_rule` |
| `POST /api/rules/propose` | `{insight, model?, context_sql?}` → `ProposeOut` | as `/api/ask` |

Every error body is `{"detail": {"error": "<code>", "reason": "<human sentence>"}}` (FastAPI's
own 422 validation errors keep FastAPI's shape). Any route that needs the database returns
**503 `database_unavailable`** when the file is missing (an exception handler for
`db.DatabaseMissing`; the reason leaves out the path, which is logged). `LLMError` is mapped the same way, by one
exception handler (`NoRecording` → 404 `no_recording`, anything else → 503 `llm_unavailable`). `question` and `insight`
are stripped before the `min_length=1` check, so whitespace-only text is a 422.

`AskOut`: `status` (`ok` · `needs_clarification` · `unanswerable` · `failed` · `refused`), `sql`
(what ran, with any forced LIMIT), `explanation`, `assumptions[]`, `clarifying_question`,
`missing` (`unanswerable`: what the data lacks, one sentence), `columns[]`,
`rows[][]`, `row_count`, `truncated`, `limit_added`, `query_ms`, `summary`, `grounding`
(`{checked, ungrounded[]}`: figures in `summary` not found in the result; `checked` false without a summary), `attempts[]`
(`{sql, error, stage: guard|execute|output|null}`), `error`, `refusal_category`, `usage`
(`{input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens, cost_usd,
calls}`), `latency_ms`, `replayed`, `hand_authored`, `base_rate` (overall labelled fraud rate, a fraction),
`discovery_base_rate`, `holdout_base_rate` (all `null` unless `status` is `ok`).

`RuleEvaluationOut`: `where_clause`, `windows[]` (discovery then holdout: `transactions,
labelled, fraud, alerts, labelled_alerts, unlabelled_alerts, fraud_caught, precision, recall,
base_rate, lift, alert_rate, alerts_per_day`; ratios are `null` when undefined), `sample_columns`,
`sample_rows` (≤ 10 flagged holdout rows), `query_ms`, `warnings[]`, `verdict`
(`{holds, label: "Holds up"|"Does not hold up", reasons[]}`, from `rules.judge`).

`ProposeOut`: like `AskOut`'s envelope (`status`, `attempts[]` of `{where_clause, error}`,
`usage`, `latency_ms`, `replayed`, `hand_authored`, `clarifying_question`, `refusal_category`) plus
`where_clause`, `rationale`, `assumptions[]`, `evaluation` (a `RuleEvaluationOut` or `null`).

## Startup and static serving

- **Lifespan warm-up**: at startup the window totals and the overall base rate are computed once
  (in the threadpool) so the first rule evaluation and the first answer are not ~1.4 s slower. A
  missing/unreadable database only logs a warning; `/api/health` reports `degraded`.
- **Frontend**: when `frontend/dist/index.html` exists (`make web-build`) the API serves it: `/assets/*`
  statically, any other non-`/api` GET returns a file from `dist` or else `index.html` (client routes
  `/rules`, `/evals`). The catch-all is registered last; `/api/*` paths that match no route return a
  JSON 404, never `index.html`. Without a build nothing is mounted (the Vite dev server is used).
  Tests pass `frontend_dist=` explicitly so a local build does not change them.

## Things to know before editing

- Routes are sync `def` on purpose: SQLite and the Anthropic client block, so FastAPI runs them
  in its threadpool. Each request opens its own read-only connection (`Context.connect`).
- `/api/ask` and `/api/rules/propose` return **200 for model-level outcomes** (failed,
  clarification, unanswerable, refusal) — the UI renders them; HTTP errors are for bad input or an
  unreachable model.
- **Usage events** (`fsm_assistant.events`, off when `FSM_EVENTS_PATH` is empty): `/api/ask` logs
  `answer_returned` (question, SQL, status, repairs = attempts − 1, latency, cost, model, row
  count; never rows), `/api/query` with `from_sql` logs `sql_edited` (with `ok`, also when the guard or the database rejects it), `/api/rules/evaluate` logs
  `rule_evaluated`, `/api/rules/propose` logs `rule_proposed` (both with the holdout precision /
  recall / alerts), `/api/events` logs the browser's `rule_saved`. Every route reads the optional
  `X-FSM-Session` header (the browser's per-session UUID; absent = null). Logging runs after the
  work and swallows its own failures. A 404/503 from `/api/ask` (`LLMError`, `DatabaseMissing`)
  is caught in the endpoint, logged as `answer_returned` status `error` and re-raised. `/api/events`
  rejects non-finite numbers with 422 `invalid_event` (checked in the route: FastAPI cannot encode
  NaN into its own 422 body). To log a new field, add it to `EVENT_FIELDS` in the core.
- `/api/query` is an addition beyond the original brief: it lets the FSM edit the generated
  SQL and rerun it, through the same guard.
- Keep the response models in step with the core dataclasses (`AskResult`, `RuleEvaluation`,
  `RuleProposal`): routes return `dataclasses.asdict(...)` and Pydantic filters it.

## Known issues

None yet.

## Post-mortems

- **Missing database gave bare 500s (T-50).** Only `/api/health` caught the missing file; every
  other route let `FileNotFoundError` from `ctx.schema` / `ctx.connect()` escape. One exception
  handler for `DatabaseMissing` covers every route, present and future.
