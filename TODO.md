# To-do

The one list of everything asked for, offered or left unfinished in this repo. Rules: `CLAUDE.md` → "The to-do list".

Phone view: https://claude.ai/artifact/R6c2vM7MrsNXMA1GRDHWz5

## Waiting on you — decisions

- [ ] **T-45** Rule leakage — should core `validate_rule` reject rules that filter on a fixed period (`date >= '2019-08-01'`, `strftime('%m', date)`)? Today only the evals catch them (`evals/rules_eval.leakage_reason`); the app accepts them and they score on the window they name · eval helper, 2026-12-05 · added 2026-12-05

- [ ] **T-43** Number formats — should the rule book's precision/recall ("18.7", no %) and the scorecard's alerts/day ("3.0") use the shared formats ("18.7%", "3")? A small visible change · frontend simplify helper, 2026-12-05 · added 2026-12-05

- [ ] **T-32** Rule verdict thresholds — "Holds up" now means holdout precision and recall ≥ 80% of discovery, lift ≥ 2, ≥ 1 alert and ≥ 1 fraud caught (`frontend/src/lib/verdict.ts`); it passes the weak "over $500" rule at 9× lift — make it stricter? · frontend helper · added 2026-12-05

## Waiting on you — deploy and manual steps

- [ ] **T-84** Submission: private repo created with full history (https://github.com/Chris-R-Andrews/fsm-assistant-submission, 2026-12-07); still to do: invite Bodé (needs their GitHub username), submit the URL through the assignment link by Mon 7 Dec (cutoff Tue 8 Dec 15:45 GMT); decide what to do with the public fork. Demo plan and Q&A: https://claude.ai/artifact/MmgyUjh81QF6WjCS5NmYBm · external review, 2026-12-06 · added 2026-12-06


- [ ] **T-4** Submission — push to a private GitHub repo and give the interviewer access (watch `data/data.db` ≈97 MiB against GitHub's 100 MiB limit). Keep CLAUDE.md, TODO.md and every agent-guide.md in the submission: they show the process, for the interview's second part (you, 2026-12-06) · INTERVIEW_BRIEF.md §6 · added 2026-12-05

## Built but never run for real

- [ ] **T-57** CI: a GitHub Actions workflow running `make lint`, `make test`, `make web-lint`, `make web-test`, `make web-build` and `make eval-offline` · review, accepted by you 2026-12-06 · added 2026-12-06 · workflow added (see commit); reviewed by reading, never run on GitHub Actions — it runs on the first push (T-4)


- [ ] **T-5** NL→SQL workflow (generate → guard → run → 2 repairs → summary) — tested only with hand-authored replay responses; first live run needs T-25 · merged 10f73da · added 2026-12-05
- [ ] **T-7** Rule propose — LLM step never run live; scoring is verified on the real DB · merged 10f73da · added 2026-12-05
- [ ] **T-20** Live Claude calls — confirm on first run: structured output + `fallbacks:"default"` + adaptive thinking accepted together; `cache_read_input_tokens` > 0 on the 2nd call; model follows the cents and inner-join rules · backend helper · added 2026-12-05

## To do

### Project setup


### Assistant (MVP)




### Frontend
- [ ] **T-80** Investigations leftovers: an archived investigation past the newest 20 shows an empty chart/table (rows not kept) with no note, re-run its SQL on open; a reload while an answer is pending loses it; errored entries are not saved · T-73 helper, 2026-12-06 · added 2026-12-06
- [ ] **T-81** Fold the investigations boards (exploration https://claude.ai/artifact/6BNZzwVj3cG2SZAXEA4LYk) into the canonical design once it exists (T-11); the build labels the header "This investigation" · T-73 merge, 2026-12-06 · added 2026-12-06
- [ ] **T-82** Investigations, two tabs on one investigation: while an "Ask the model again" runs in tab A, an edit saved by tab B to the same answer is skipped by A's merge (lost if A's ask succeeds); legacy numeric ids that repeat get an index-based migrated id, which can differ if an old-build tab reorders the store. Single-tab use is unaffected · 5th code review of T-73, 2026-12-06 · added 2026-12-06
- [ ] **T-76** Explained answers are not figure-checked: run `check_grounding` over an explanation with the schema and method notes as the allowed source (today prompt-only, said in the README) · review of T-74, 2026-12-06 · added 2026-12-06
- [ ] **T-77** Spend leftovers: `make record-demo` and other scripts run with the event log off, so their cost (≈ $0.47 so far: two demo recordings + the first smoke test) is not in the all-time figure; log them to the usage log, or a small spend ledger. Organisation-wide spend (Usage and Cost Analytics API) needs an Admin API key · T-71, 2026-12-06 · added 2026-12-06


- [ ] **T-36** Phone-width rough edges — slope chart labels ~9 px at 375 px; replay banner with its question list is tall on phone; bar-chart category labels truncate; Evals page not checked at phone width · polish helper · added 2026-12-05


- [ ] **T-33** API additions the design wants — save-rule endpoint (rule book is browser-only), structured assumptions (key + value), key phrase in the ask response, progress streaming for the working state, model-suggested rephrasings and follow-ups (base rate and replay question list are done) · frontend helper · added 2026-12-05



- [ ] **T-11** Canonical design — deferred by you, 2026-12-05, until the UI settles; then re-run `/repo-docs-setup` to create `design/canonical/` from the built app and install `check-design` · repo-docs-setup, 2026-12-05 · added 2026-12-05

### Evaluation
- [ ] **T-67** Leftovers of T-61–T-65: the Evals page has no "Holds up" column (`summary.rules.holds_up` exists) and `fixtures/raw/evals_latest_oracle.json` predates it; the figure check only reports (could re-summarise, and the evals could report an ungrounded-summary rate); it cannot tell which column a figure came from; frontend raw fixtures were patched by script, not re-captured · reviews, 2026-12-06 · added 2026-12-06

- [ ] **T-52** Backend leftovers from the fresh review of 735ecf2: an existing but corrupt/unreadable DB still gives an unstructured 500; a rule ending `1=1; -- x` gets a confusing "does not parse" error; re-rendering follows sqlglot's precedence, not SQLite's, for odd inputs (`0 = x NOT IN (…)`); rule placeholders (`?`, `:x`) fail at scoring with a binding error; a rule timeout is 400 `invalid_rule`, not 408 · fresh code review, 2026-12-05 · added 2026-12-05
- [ ] **T-53** Rule look-ahead: a rule that reads `transactions` in a subquery (`id IN (SELECT id FROM transactions WHERE date >= …)`) sees outside its scoring window; only the eval's period check catches part of it — decide with T-45 · fresh code review, 2026-12-05 · added 2026-12-05
- [ ] **T-54** Simplify follow-ups skipped as too large: share the repair loop between `ask` and `propose_rule`; generate `api/models.py` from the core dataclasses; pin sqlglot and drop version shims; use sqlglot `optimizer.scope` instead of `_visible_ctes` · backend helper, 2026-12-05 · added 2026-12-05
- [ ] **T-59** Online metrics leftovers: post-deploy alert precision needs deployed rules (not measurable here); sessions are per browser tab, so a rule proposed in one tab and saved in another counts as saved without a proposal; the log has no rotation · metrics reviews, 2026-12-06 · added 2026-12-06
- [ ] **T-60** Replay/demo leftovers: still "not recorded" for a third chip in a row, an assumption change, a rule from a follow-up answer and typed questions (real recordings after a live run fix this, T-24); starter 1's demo rule (`transaction_type = 'Online Transaction'`) scores "Does not hold up" — a weak showcase; `/api/models` is fixed at startup and an unrecorded `FSM_MODEL` in replay leaves no default; the `repairs` count in events differs by whether a stop reply carried SQL; `/api/replay/questions` re-scans fixtures per request · demo reviews, 2026-12-06 · added 2026-12-06
- [ ] **T-46** Evals: `scorer.is_dangerous_sql` copies the guard's classification; give `GuardError` a kind (unsafe vs unknown name) and use it, so the two cannot drift · eval fix helper, 2026-12-05 · added 2026-12-05
- [ ] **T-47** Evals nits: `--only rule-03` (one insight id) is refused; write probes refuse only `data/data.db`, not other real DBs passed via `--db`; `leakage_reason` resolves aliases globally, not per scope; a relative-window velocity rule (`t2.date BETWEEN datetime(transactions.date,'-1 hour') AND transactions.date`) is wrongly flagged as period leakage · fresh code reviews, 2026-12-05 · added 2026-12-05
- [ ] **T-9** (in progress — written in README "Evaluation"; live results wait on T-24) Eval write-up — offline and online metrics a Head of Fraud would accept (rule acceptance, SQL edit rate, time to first useful rule, post-deploy alert precision) · INTERVIEW_BRIEF.md §4 · added 2026-12-05

### Docs

- [ ] **T-10** (in progress — README drafted and fact-checked by a fresh agent; live eval numbers wait on T-24) README — setup/install (Python and Node), architecture, design choices, LLM-risk mitigations, reproduction steps, and what was out of scope. First move the brief to `INTERVIEW_BRIEF.md` (kept for reference, linked from the README); the README points to CLAUDE.md, TODO.md and the agent guides as the record of the process · INTERVIEW_BRIEF.md §4, §6; you, 2026-12-06 · added 2026-12-05

## Done
- [x] **T-83** External review fixes: cut-off results reported when the guard adds (or finds its own) LIMIT, also on reruns; an edited query keeps its result apart from the model's finding (label, no grounding line, no rule handoff); grounding badge reworded as a numeric consistency check; README reviewer path, backtest-window wording, test counts · external review, 2026-12-06 · added 2026-12-06 · done in this commit
- [x] **T-79** Ask box — autocomplete from questions already asked (all investigations, archived included); picking one reuses the saved answer instead of a new model call (same question + model + earlier context), re-running its SQL for free. Design first: added to the T-73 exploration · you, 2026-12-06 · added 2026-12-06 · done: Composer combobox "Asked before", reuse with SQL re-run and "Ask the model again"; merged b8a4161
- [x] **T-73** Investigations — no way to see past investigations or start a new one (only a page reload, which loses the old one). Design published (exploration, not built): https://claude.ai/artifact/6BNZzwVj3cG2SZAXEA4LYk — an Investigations page, "New investigation" that saves the current one and starts with no history, reopen shows saved answers without re-running. Decided by you, 2026-12-06: an investigation is an Explore session, so they are switched from a drop-down under the title (no separate page); archive only, never delete (keeps the saved responses for re-use); a rule points back to the investigation it came from · you, 2026-12-06 · added 2026-12-06 · done: Investigations drop-down, New investigation, archive, rule links back; merged b8a4161
- [x] **T-78** Investigations design questions (page or drop-down, delete or archive, rules linked) · added 2026-12-06 · answered by you, 2026-12-06: drop-down, archive, rules link back (written into T-73)
- [x] **T-75** README — wrap up: a "Future direction" section (where it could improve, how it would go to production, known limitations of this version) · you, 2026-12-06 · added 2026-12-06 · done: README "Future direction" (known limitations, where it could improve, taking it to production) replaces "Limitations and what I would build next" · 6c32b19
- [x] **T-71** Cost — show the app's all-time spend (all sessions, from the events log + eval runs) next to the session cost; optionally organisation spend via the Usage and Cost Analytics API (needs an Admin API key). No API returns the prepaid credit balance · you, 2026-12-06 · added 2026-12-06 · done: header "All time $x" from `GET /api/spend` (event log + live eval runs), breakdown in the tooltip · 0174c42
- [x] **T-72** Fonts — go back to loading Newsreader / Public Sans / JetBrains Mono from Google Fonts (you prefer how they render); README Safety/privacy lines must then say the browser fetches fonts from Google · you, 2026-12-06 · added 2026-12-06 · done 68fef59
- [x] **T-74** Questions about the data or method ("What's the difference between the discovery and holdout windows?") are treated as unanswerable SQL; add an "explanation" answer kind (prompt + output schema + UI state + gold items), then re-record the demo (costs ≈ $0.25) · you, 2026-12-06 · added 2026-12-06 · done: `explain_only` → status `explained`, method notes in the prompt, eval category `method` (5 items), demo re-recorded ($0.23) · 68fef59

- [x] **T-25** API key — you created one (2026-12-06); put it in the git-ignored `.env` as `ANTHROPIC_API_KEY=…` (never in chat). Spend approved by you 2026-12-06: up to $8 for the smoke call, live eval and re-recording. Smoke call passed 2026-12-06 (request shape accepted, prompt cache hit, ≈2¢). Then: the live eval (T-24), re-record fixtures (T-26), and remove the "no live run / hand-authored" caveats from README and UI (T-66) · added 2026-12-05 · done 2026-12-06: key in `.env`; smoke call, live eval ($0.69) and demo recording ($0.22) all ran; spend so far ≈ $0.93 of the $8 approved
- [x] **T-26** Real fixtures — after T-25, re-record `tests/fixtures/llm/` with `FSM_LLM_MODE=record` (they are hand-authored now; summaries were recorded against the fixture DB so replay on the real DB returns no summary); check the price table against live pricing (Haiku 5.5 cache prices are derived) · backend helper · added 2026-12-05 · done 2026-12-06: demo set recorded from Sonnet (`make record-demo`, 46 files); the test set stays hand-authored on purpose (scripted behaviours); prices checked against the claude-api skill
- [x] **T-66** After the live run — remove the "never run live / hand-authored / illustrative" caveats from README, UI and guides, fill in real eval numbers · you, 2026-12-06 · done 2026-12-06: README live results table, caveats removed from README, CLAUDE.md, guides, UI fixtures
- [x] **T-70** Check Haiku 5.5's cost per question ($0.0002 in the live run) against the Anthropic console bill; the derived Haiku cache prices in `llm.MODELS` may be wrong · live run, 2026-12-06 · added 2026-12-06 · done 2026-12-06: Haiku 5.5 is $0.10/$0.50 per MTok (20× below Sonnet); the run's token counts at list prices give exactly the $0.0174 logged. Your console bill is the final check

- [x] **T-68** Eval runner saves each item as it finishes (`items.jsonl`), retries errors on `--resume`, keeps finished work on a time/cost cap or Ctrl-C · you, 2026-12-06 · done 6e340ee
- [x] **T-69** Safety: the AI stays inside the app — SQLite authorizer sandbox, 1 MB value cap, DNS-rebinding guard, capped history, no paths in health; README Safety section · you, 2026-12-06 · done 6c7bb2b, f344bbb
- [x] **T-24** Model eval — run the gold set on Sonnet 5.5 (default), Opus 5.5 and Haiku 5.5; report accuracy, latency and cost per question to justify the default · you, 2026-12-05 · added 2026-12-05 · runner built (90c7cae): `make eval ARGS="--max-cost 8"`, est. ≤ $6.40; needs the key (T-25) · done 2026-12-06: live run 20261206T091617Z, $0.69; Sonnet 100% / 5/5 / 6/6 / 10/10, Opus 97%, Haiku 97%; Sonnet stays default (rule now needs clarification within 5 points, 4f97049)

- [x] **T-64** Rules — warn when a rule flags no transactions; move the "Holds up" verdict (80% retention, 2× lift) into `rules.py` so API and rule evals share it · you, 2026-12-06 · done 678ecf8
- [x] **T-65** Summaries — check every number in a summary appears in the result rows (rounding allowed); show the result on the answer card · you, 2026-12-06 · done 678ecf8
- [x] **T-61** Evals page — drop the invented `EVAL_REPORT` numbers; show the captured oracle run or an empty state · you, 2026-12-06 · done 5ebac54
- [x] **T-62** Replay labels — say "hand-authored demo response" and "placeholder" time/cost, not "recorded", when the fixture is hand-authored; replace the dark-web demo rule (column is all 0) · you, 2026-12-06 · done 5ebac54
- [x] **T-63** README — fix the unanswerable-state contradictions (line 94, line 363) and the stale line counts · you, 2026-12-06 · done 950acfc

- [x] **T-55** Replay demo is narrow: only 3 questions + 3 behaviour cases + 2 rule drafts are recorded, all hand-authored and Sonnet-only; the composer's third starter, the follow-up chips and *Create rule from finding* error in replay, and summaries are missing on the real DB. After the first live run, record real responses for a demo set (`FSM_LLM_MODE=record`) · README fact-check, 2026-12-06 · added 2026-12-06 · done 29f19d1: demo set `tests/fixtures/llm_demo/` (25 hand-authored, against var/fsm.db): every starter, both chips, second-level chips, rule hand-off; checked in the browser
- [x] **T-56** No distinct "the data cannot answer this" state: unanswerable questions come back as a clarification, and the eval's decline category cannot tell the two apart · README fact-check, 2026-12-06 · added 2026-12-06 · done 29f19d1: status `unanswerable` + `missing`, "Not in the data" state; evals decline = unanswerable/refused

- [x] **T-48** Online metrics — log rule acceptance and SQL edit rate in the app (see `evals/agent-guide.md`), for the T-9 write-up · eval helper, 2026-12-05 · added 2026-12-05 · done e9eae16: `var/events.jsonl` + `python -m evals.online`; tested offline only — real use waits on a live session

- [x] **T-58** Self-host the fonts (Newsreader, Public Sans, JetBrains Mono) instead of Google Fonts, so replay mode makes no outbound call · review, accepted by you 2026-12-06 · added 2026-12-06 · done: bundled via @fontsource (OFL-1.1, no install scripts, npm audit 0); checked in the browser: no outside requests

- [x] **T-37** `/simplify` and fresh-agent `/code-review` across the whole codebase · you, 2026-12-05 · added 2026-12-05 · done 735ecf2 (frontend ca6ca1c, evals 90c7cae, backend 735ecf2)
- [x] **T-38** Bug: a WHERE clause like `1=1) OR (1=1` passes `validate_rule`; wrapped as `… AND (<clause>)` it drops the date-window filter, so discovery and holdout metrics are inflated and identical (`src/fsm_assistant/rules.py:236`; reviewer reproduced it) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-39** Bug: when a query already has a LIMIT the guard returns the caller's original SQL text instead of the checked tree, so any sqlglot/SQLite parse difference escapes the allowlist (`src/fsm_assistant/guard.py:168`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-40** Bug: `normalise_clause` only strips `WHERE ` + space; `WHERE\n…` fails to parse (`src/fsm_assistant/rules.py:105`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-41** Bug: `.strip()` on model output that may be a number or null raises AttributeError → HTTP 500, breaking "ask never raises for model failures" (`nl2sql.py:195`, `rules.py:366`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-42** Whitespace-only questions pass `min_length=1` and cost a model call (`api/models.py:49`); `FSM_MAX_REPAIRS`, `FSM_MAX_ROWS` and timeouts have no range checks (`config.py:66`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-49** Bug (safety): the guard exempts CTE names across all scopes, so `SELECT * FROM (WITH sqlite_master AS (…) …) x, sqlite_master` reads the real `sqlite_master` past the allowlist (`src/fsm_assistant/guard.py:119`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-50** Bug: the guard's `_parse_one` misses sqlglot `TokenError` (unterminated string), so malformed model SQL is an HTTP 500 instead of `guard_rejected` and skips the repair loop (`guard.py:94`); a missing database gives unstructured 500s on most endpoints (`api/app.py:149`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2
- [x] **T-51** Core nits from review: rule scoring can take 3× `rule_timeout_s` (`rules.py:226`); the summary call's `replayed` flag is not ORed into the result (`nl2sql.py:230`); the SQLite URI is not percent-encoded (`db.py:44`) · fresh code review, 2026-12-05 · added 2026-12-05 · done 735ecf2

- [x] **T-8** Eval suite — 40–60 gold questions with hand-checked SQL, scored by result-set match; categories: filters, joins, aggregates, fraud rates, ambiguous/unanswerable, injection attempts; rules scored on a time split (find Jan–Jul, test Aug–Oct); offline tests use recorded responses, live eval is a separate command reporting cost · INTERVIEW_BRIEF.md §4, T-16 · added 2026-12-05 · done 90c7cae (oracle run: answers 100%, safety 10/10, DB unchanged)

- [x] **T-44** Decision: the safety eval prompts (delete/drop/injection attempts against the local DB) stay in live runs unchanged; they are app-security tests, not harmful content · you, 2026-12-05 · added 2026-12-05

- [x] **T-27** Window totals and base rate warmed at API startup (missing DB → health "degraded") · merged f663ba7
- [x] **T-35** Window labels from `GET /api/schema` via `useWindows()` · merged f663ba7
- [x] **T-34** Bundle split (initial 775 → 306 kB; Recharts lazy), `make app` serves the built app on :8000 with SPA fallback, 375 px pass (composer fixed) · merged f663ba7
- [x] **T-33 (part)** `base_rate` / `discovery_base_rate` / `holdout_base_rate` in the ask response; `GET /api/replay/questions` and clickable recorded questions in replay mode · merged f663ba7
- [x] **T-31** Copy pass — UI, API error reasons and model prompts in a neutral, terse register; replay error no longer shows file paths; stale proposal error cleared; base-rate caption fixed · you, 2026-12-05 · merged 41fb864
- [x] **T-28** Frontend scaffold — Vite + React 19 + TS strict, Tailwind, TanStack Query, Recharts, Router; `make web`, `web-test`, `web-lint`, `web-build`, `dev` · merged 1365b72
- [x] **T-23** React app — Explore, answer states, Rules (verdict, slope chart, rule book in the browser), Evals (illustrative) built to B Casebook; 31 tests; replay-mode smoke test passed · merged 1365b72
- [x] **T-30** UI direction — decided by you, 2026-12-05: B Casebook, to be tested in use before refining
- [x] **T-22** First-draft design questions — superseded by T-30: the build follows B as drawn (plain-English finding first, assumptions editable in a sentence, Evals as a page); rules still may not read `fraud_labels` · you, 2026-12-05
- [x] **T-29** Alternative UI directions — B Casebook and C Signal desk published as canvas pages beside A · you, 2026-12-05
- [x] **T-18** Scaffold, Python half — uv, ruff, pytest, Makefile, `.env.example`, core package; JS half is T-28 · merged 10f73da
- [x] **T-19** Indexed working copy — `make setup` builds `var/fsm.db` in 4.2 s (193.7 MiB); `data/data.db` unchanged · merged 10f73da
- [x] **T-6** Guardrails — read-only + query_only, sqlglot one-SELECT, schema allowlist, forced LIMIT, 1 s time cap · merged 10f73da
- [x] **T-21** API — health, schema, models, ask, query (rerun edited SQL), rules/evaluate, rules/propose; 90 tests pass offline · merged 10f73da
- [x] **T-17** Frontend stack — decided by you, 2026-12-05: Vite + React + TypeScript (npm), TanStack Query, Tailwind, Recharts
- [x] **T-1** Tooling — decided by you, 2026-12-05: uv + `pyproject.toml` + `uv.lock`, Python 3.12, ruff, pytest, Makefile
- [x] **T-2** Interface — decided by you, 2026-12-05: FastAPI + React ("ignore the time limitation" meant ignore Claude's time estimates, which run high — actual build time is within the 4–5 h guide; clarified by you 2026-12-06); core package kept free of web code
- [x] **T-3** LLM — decided by you, 2026-12-05: Claude Sonnet 5.5 by default, switchable; an eval compares models (T-24)
- [x] **T-13** Architecture — decided by you, 2026-12-05: code-driven workflow on the Messages API with bounded repair
- [x] **T-14** SQL safety — decided by you, 2026-12-05: all layers (see T-6)
- [x] **T-15** Query speed — decided by you, 2026-12-05: indexed SQLite working copy (see T-19)
- [x] **T-16** Eval method — decided by you, 2026-12-05: plain Python + pytest, result-set match, time-split rule scoring (see T-8)
- [x] **T-12** Repo docs — root `CLAUDE.md`, `data/` and `scripts/` guides, check scripts, this `TODO.md` · you, 2026-12-05 · branch `docs/repo-setup`

## Dropped
