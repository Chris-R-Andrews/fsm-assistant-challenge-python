# To-do

The one list of everything asked for, offered or left unfinished in this repo. Rules: `CLAUDE.md` → "The to-do list".

Phone view: https://claude.ai/artifact/R6c2vM7MrsNXMA1GRDHWz5

## Waiting on you — decisions

- [ ] **T-30** UI direction — pick A Ledger, B Casebook or C Signal desk (or a mix) on https://claude.ai/artifact/JxC2jgnwADDXp4JtJ7AfCb; the pick decides the API additions: saved rules need storage or an endpoint (B, C); editable assumptions need re-ask with changed assumptions (B); a live progress track needs streaming from `/api/ask` (C); a flagged "most consequential" assumption needs a severity field (C) · T-29 · added 2026-12-05
- [ ] **T-22** UI exploration — review https://claude.ai/artifact/JxC2jgnwADDXp4JtJ7AfCb and answer: (1) answer leads with plain English or with SQL? (2) assumption chips editable ("change" re-asks) or display only? (3) rule statuses Draft/Candidate/Rejected enough, or add Shortlisted/Deployed? (4) may rules read `fraud_labels`? (proposed: no — the backend already blocks it; say if you want it allowed) (5) Evals as an app page or only a report? (6) replay banner lists recorded questions or links out? (a list needs a small new endpoint) · design helper, 2026-12-05 · added 2026-12-05

## Waiting on you — deploy and manual steps

- [ ] **T-25** API key — no `ANTHROPIC_API_KEY` on this machine and no `ant` CLI; put a key in `.env` (or install `ant` and run `ant auth login`) so the assistant and the live evals can run for real · added 2026-12-05

- [ ] **T-4** Submission — push to a private GitHub repo and give the interviewer access (watch `data/data.db` ≈97 MiB against GitHub's 100 MiB limit) · README §6 · added 2026-12-05

## Built but never run for real

- [ ] **T-5** NL→SQL workflow (generate → guard → run → 2 repairs → summary) — tested only with hand-authored replay responses; first live run needs T-25 · merged 10f73da · added 2026-12-05
- [ ] **T-7** Rule propose — LLM step never run live; scoring is verified on the real DB · merged 10f73da · added 2026-12-05
- [ ] **T-20** Live Claude calls — confirm on first run: structured output + `fallbacks:"default"` + adaptive thinking accepted together; `cache_read_input_tokens` > 0 on the 2nd call; model follows the cents and inner-join rules · backend helper · added 2026-12-05
- [ ] **T-26** Real fixtures — after T-25, re-record `tests/fixtures/llm/` with `FSM_LLM_MODE=record` (they are hand-authored now; summaries were recorded against the fixture DB so replay on the real DB returns no summary); check the price table against live pricing (Haiku 5.5 cache prices are derived) · backend helper · added 2026-12-05

## To do

### Project setup


### Assistant (MVP)

- [ ] **T-27** Warm the rule-scoring window totals at API startup (first rule after start takes ~1.4 s extra) · backend helper · added 2026-12-05


### Frontend


- [ ] **T-28** Frontend scaffold — Vite + React + TS app in `frontend/`, Tailwind, TanStack Query, Recharts; Makefile targets; the JS half of T-18 · T-18 · added 2026-12-05

- [ ] **T-23** React app — build the UI from the agreed exploration · T-2 · added 2026-12-05
- [ ] **T-11** Canonical design — once the UI is built, re-run `/repo-docs-setup` to create `design/canonical/` and install `check-design` · repo-docs-setup, 2026-12-05 · added 2026-12-05

### Evaluation

- [ ] **T-8** Eval suite — 40–60 gold questions with hand-checked SQL, scored by result-set match; categories: filters, joins, aggregates, fraud rates, ambiguous/unanswerable, injection attempts; rules scored on a time split (find Jan–Jul, test Aug–Oct); offline tests use recorded responses, live eval is a separate command reporting cost · README §4, T-16 · added 2026-12-05
- [ ] **T-24** Model eval — run the gold set on Sonnet 5.5 (default), Opus 5.5 and Haiku 5.5; report accuracy, latency and cost per question to justify the default · you, 2026-12-05 · added 2026-12-05
- [ ] **T-9** Eval write-up — offline and online metrics a Head of Fraud would accept (rule acceptance, SQL edit rate, time to first useful rule, post-deploy alert precision) · README §4 · added 2026-12-05

### Docs

- [ ] **T-10** README — setup/install (Python and Node), architecture, design choices, LLM-risk mitigations, reproduction steps, and what was out of scope · README §4, §6 · added 2026-12-05

## Done

- [x] **T-29** Alternative UI directions — B Casebook and C Signal desk published as canvas pages beside A · you, 2026-12-05
- [x] **T-18** Scaffold, Python half — uv, ruff, pytest, Makefile, `.env.example`, core package; JS half is T-28 · merged 10f73da
- [x] **T-19** Indexed working copy — `make setup` builds `var/fsm.db` in 4.2 s (193.7 MiB); `data/data.db` unchanged · merged 10f73da
- [x] **T-6** Guardrails — read-only + query_only, sqlglot one-SELECT, schema allowlist, forced LIMIT, 1 s time cap · merged 10f73da
- [x] **T-21** API — health, schema, models, ask, query (rerun edited SQL), rules/evaluate, rules/propose; 90 tests pass offline · merged 10f73da
- [x] **T-17** Frontend stack — decided by you, 2026-12-05: Vite + React + TypeScript (npm), TanStack Query, Tailwind, Recharts
- [x] **T-1** Tooling — decided by you, 2026-12-05: uv + `pyproject.toml` + `uv.lock`, Python 3.12, ruff, pytest, Makefile
- [x] **T-2** Interface — decided by you, 2026-12-05: FastAPI + React, ignoring the 4–5 h limit for now; core package kept free of web code
- [x] **T-3** LLM — decided by you, 2026-12-05: Claude Sonnet 5.5 by default, switchable; an eval compares models (T-24)
- [x] **T-13** Architecture — decided by you, 2026-12-05: code-driven workflow on the Messages API with bounded repair
- [x] **T-14** SQL safety — decided by you, 2026-12-05: all layers (see T-6)
- [x] **T-15** Query speed — decided by you, 2026-12-05: indexed SQLite working copy (see T-19)
- [x] **T-16** Eval method — decided by you, 2026-12-05: plain Python + pytest, result-set match, time-split rule scoring (see T-8)
- [x] **T-12** Repo docs — root `CLAUDE.md`, `data/` and `scripts/` guides, check scripts, this `TODO.md` · you, 2026-12-05 · branch `docs/repo-setup`

## Dropped
