# To-do

The one list of everything asked for, offered or left unfinished in this repo. Rules: `CLAUDE.md` → "The to-do list".

Phone view: https://claude.ai/artifact/R6c2vM7MrsNXMA1GRDHWz5

## Waiting on you — decisions

- [ ] **T-1** Tooling — pick the Python tooling (uv / poetry / pip / Docker) to scaffold with · recommended: uv + pyproject + uv.lock, Python 3.12, ruff, pytest, Makefile · README §6 · added 2026-12-05
- [ ] **T-2** Interface — choose the UI: terminal app, or a frontend (e.g. Streamlit / web); a UI also starts the canonical design · recommended: Streamlit over a UI-free core package, plus a thin CLI for evals · README §5 · added 2026-12-05
- [ ] **T-3** LLM — confirm the provider/model for NL→SQL (default: latest Claude) and how the API key is supplied · recommended: Claude Opus 5.5 by default, model set by env var, eval compares Opus/Sonnet/Haiku 5.5; `.env` key + replay mode with no key · added 2026-12-05
- [ ] **T-13** Architecture — code-driven workflow on the Messages API (generate → validate → run → bounded repair) vs single-shot vs an agent framework vs Managed Agents · recommended: the workflow · added 2026-12-05
- [ ] **T-14** SQL safety — layered guard: read-only URI + `PRAGMA query_only`, sqlglot parse to one SELECT, table/column allowlist, LIMIT, time cap · recommended: all layers · added 2026-12-05
- [ ] **T-15** Query speed — indexed working copy of `data.db` built by `make setup` vs DuckDB vs as-is · recommended: indexed SQLite copy (rules stay SQLite SQL) · added 2026-12-05
- [ ] **T-16** Eval method — gold NL→SQL set scored by result-set match, safety/unanswerable cases, rules scored on a time split (train Jan–Jul, test Aug–Oct) · recommended: plain Python + pytest, cost per run reported · added 2026-12-05

## Waiting on you — deploy and manual steps

- [ ] **T-4** Submission — push to a private GitHub repo and give the interviewer access (watch `data/data.db` ≈97 MiB against GitHub's 100 MiB limit) · README §6 · added 2026-12-05

## Built but never run for real

## To do

### Assistant (MVP)

- [ ] **T-5** NL→SQL — translate an FSM's natural-language question into accurate, read-only SQL over `data/data.db` and show results · README §5 (core MVP) · added 2026-12-05
- [ ] **T-6** Guardrails — read-only connection, SQL validation (SELECT only, schema-checked tables/columns), row/time limits, show the SQL to the user · README §4 (GenAI limitations) · added 2026-12-05
- [ ] **T-7** Insight → rule — turn a pattern into a `WHERE` clause on `transactions`, validated by executing it and reporting precision / recall / lift against `fraud_labels` · README §3 · added 2026-12-05

### Evaluation

- [ ] **T-8** Eval suite — gold set of NL questions with reference SQL, scored by result-set match (execution accuracy), plus rule-quality metrics; runnable offline · README §4 · added 2026-12-05
- [ ] **T-9** Eval write-up — offline and online metrics a Head of Fraud would accept (adoption, rule hit-rate, false positives) · README §4 · added 2026-12-05

### Docs

- [ ] **T-10** README — setup/install, architecture, design choices, LLM-risk mitigations, reproduction steps, and what was out of scope · README §4, §6 · added 2026-12-05
- [ ] **T-11** Canonical design — once a UI exists, re-run `/repo-docs-setup` to create `design/canonical/` and install `check-design` · repo-docs-setup, 2026-12-05 · added 2026-12-05

## Done

- [x] **T-12** Repo docs — root `CLAUDE.md`, `data/` and `scripts/` guides, check scripts, this `TODO.md` · you, 2026-12-05 · branch `docs/repo-setup`

## Dropped
