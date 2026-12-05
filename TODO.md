# To-do

The one list of everything asked for, offered or left unfinished in this repo. Rules: `CLAUDE.md` → "The to-do list".

Phone view: https://claude.ai/artifact/R6c2vM7MrsNXMA1GRDHWz5

## Waiting on you — decisions

- [ ] **T-22** UI exploration — review https://claude.ai/artifact/JxC2jgnwADDXp4JtJ7AfCb and answer: (1) answer leads with plain English or with SQL? (2) assumption chips editable ("change" re-asks) or display only? (3) rule statuses Draft/Candidate/Rejected enough, or add Shortlisted/Deployed? (4) may rules read `fraud_labels`? (proposed: no) (5) Evals as an app page or only a report? (6) replay banner lists recorded questions or links out? · design helper, 2026-12-05 · added 2026-12-05

## Waiting on you — deploy and manual steps

- [ ] **T-25** API key — no `ANTHROPIC_API_KEY` on this machine and no `ant` CLI; put a key in `.env` (or install `ant` and run `ant auth login`) so the assistant and the live evals can run for real · added 2026-12-05

- [ ] **T-4** Submission — push to a private GitHub repo and give the interviewer access (watch `data/data.db` ≈97 MiB against GitHub's 100 MiB limit) · README §6 · added 2026-12-05

## Built but never run for real

## To do

### Project setup

- [ ] **T-18** (in progress — backend helper) Scaffold — uv project (Python 3.12, `pyproject.toml`, `uv.lock`), ruff, pytest, Makefile (`setup`, `app`, `test`, `eval`), `.env.example`, core package with no web code, FastAPI app, React app · T-1, T-2 · added 2026-12-05
- [ ] **T-19** (in progress — backend helper) Indexed working copy — `make setup` copies `data/data.db` and adds indexes (card, merchant, date, labels); never modify the provided file · T-15 · added 2026-12-05

### Assistant (MVP)

- [ ] **T-5** (in progress — backend helper) NL→SQL — workflow on the Messages API: generate SQL (structured output) → validate → run read-only → at most 2 repair attempts with the error → summarise; show SQL, row count and assumptions · README §5, T-13 · added 2026-12-05
- [ ] **T-6** (in progress — backend helper) Guardrails — read-only URI + `PRAGMA query_only`, sqlglot parse to exactly one SELECT, table/column allowlist from the schema, forced LIMIT, time cap · README §4, T-14 · added 2026-12-05
- [ ] **T-7** (in progress — backend helper) Insight → rule — turn a pattern into a `WHERE` clause on `transactions`, validated by executing it and reporting precision / recall / lift / alert volume against `fraud_labels` · README §3 · added 2026-12-05
- [ ] **T-20** (in progress — backend helper) Model config — Claude Sonnet 5.5 by default, model switchable by env var (and in the UI); schema prompt cached; key from git-ignored `.env`; replay mode with recorded responses so tests and a demo need no key · T-3 · added 2026-12-05
- [ ] **T-21** (in progress — backend helper) API — FastAPI endpoints for ask (question → SQL + results), rule evaluate, schema; the core package does the work · T-2 · added 2026-12-05

### Frontend

- [ ] **T-23** React app — build the UI from the agreed exploration · T-2 · added 2026-12-05
- [ ] **T-11** Canonical design — once the UI is built, re-run `/repo-docs-setup` to create `design/canonical/` and install `check-design` · repo-docs-setup, 2026-12-05 · added 2026-12-05

### Evaluation

- [ ] **T-8** Eval suite — 40–60 gold questions with hand-checked SQL, scored by result-set match; categories: filters, joins, aggregates, fraud rates, ambiguous/unanswerable, injection attempts; rules scored on a time split (find Jan–Jul, test Aug–Oct); offline tests use recorded responses, live eval is a separate command reporting cost · README §4, T-16 · added 2026-12-05
- [ ] **T-24** Model eval — run the gold set on Sonnet 5.5 (default), Opus 5.5 and Haiku 5.5; report accuracy, latency and cost per question to justify the default · you, 2026-12-05 · added 2026-12-05
- [ ] **T-9** Eval write-up — offline and online metrics a Head of Fraud would accept (rule acceptance, SQL edit rate, time to first useful rule, post-deploy alert precision) · README §4 · added 2026-12-05

### Docs

- [ ] **T-10** README — setup/install (Python and Node), architecture, design choices, LLM-risk mitigations, reproduction steps, and what was out of scope · README §4, §6 · added 2026-12-05

## Done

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
