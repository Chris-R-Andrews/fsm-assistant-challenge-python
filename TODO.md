# To-do

The one list of everything asked for, offered or left unfinished in this repo. Rules: `CLAUDE.md` → "The to-do list".

Phone view: https://claude.ai/artifact/R6c2vM7MrsNXMA1GRDHWz5

## Waiting on you — decisions

- [ ] **T-1** Tooling — pick the Python tooling (uv / poetry / pip / Docker) to scaffold with · README §6 · added 2026-12-05
- [ ] **T-2** Interface — choose the UI: terminal app, or a frontend (e.g. Streamlit / web); a UI also starts the canonical design · README §5 · added 2026-12-05
- [ ] **T-3** LLM — confirm the provider/model for NL→SQL (default: latest Claude) and how the API key is supplied · added 2026-12-05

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
