# CLAUDE.md

Guidance for Claude Code working in this repository.

**This file holds general rules, architecture and conventions. Directory specifics — file names,
subsystem detail, known issues — live in `agent-guide.md` files next to the code they describe.**
Read the guide for the directory you are working in before you change anything in it.

## Keeping the docs current

**Documentation is part of the change, not a follow-up.**

1. Every time you change a file, check whether its directory's `agent-guide.md` needs updating —
   and update it in the same commit. `node scripts/check-guides.mjs` flags changes that touch a
   directory without its guide (advisory).
2. Update this file when something general changes: a new pattern, convention or cross-cutting rule.
3. Put specifics in the guide, not here.
4. A new directory needs a new guide (and a row below).
5. When you fix a non-obvious bug, record *why* it happened in the relevant guide.

## The to-do list

`TODO.md` is the one list of everything asked for, promised, offered or left unfinished. The main
session keeps it (skill: `todo-list`): a request becomes an item when it is made, an accepted offer
or decision when it is given, a helper's Deviations / Unresolved when its branch is merged; an item
is ticked in the commit that finishes it. Helpers never edit it — their brief names the IDs, their
report names what is left. Nothing leaves silently: Done (with the commit) or Dropped (who and why).

## Directory guides

| Guide | Covers |
|---|---|
| [data](data/agent-guide.md) | The provided SQLite database and schema: tables, data facts, query footguns |
| [scripts](scripts/agent-guide.md) | Repo tooling: guide check, capped runner, worktree setup, working-DB build |
| [src/fsm_assistant](src/fsm_assistant/agent-guide.md) | Core package: config, read-only DB, schema context, SQL guard, LLM client (live/replay/record), NL→SQL workflow, rule scoring |
| [src/fsm_assistant/api](src/fsm_assistant/api/agent-guide.md) | FastAPI layer: endpoints, request/response contract, error codes |
| [frontend](frontend/agent-guide.md) | React app (Vite, TS, Tailwind): Explore / Rules / Evals pages, API client, answer states, fixtures, tests |
| [evals](evals/agent-guide.md) | Eval suite: gold NL→SQL set, result-set scorer, rule time-split eval, oracle/live/replay runner, model comparison report, online metrics |
| [tests](tests/agent-guide.md) | pytest suite, fixture DB, LLM replay fixtures (hand-authored test scenarios; the keyless demo recorded from Sonnet) and their format |

## The canonical design

The React app (`frontend/`) now exists, so the canonical design is due: the main session runs
`/repo-docs-setup` to create `design/canonical/`, install `check-design`, and add the
canonical-design section here. Until then the approved exploration (direction B "Casebook") is the
reference; `frontend/agent-guide.md` lists where the build deviates.

## Checks

- `make setup` — `uv sync` + build the indexed working DB `var/fsm.db` (≈5 s) + `npm ci` in `frontend/`.
- `make test` — the pytest suite, offline, ≈1 s (capped at 300 s). A single file:
  `uv run pytest tests/test_guard.py`.
- `make lint` — `ruff check` + `ruff format --check` (`make format` fixes).
- `make fixtures` — re-author the hand-written test replay fixtures after any prompt/schema-text
  change (see `tests/agent-guide.md`).
- `make record-demo ARGS=--fresh` — re-record the keyless demo set from the real model (needs the
  key, about $0.25; ask first). Needed after any prompt/schema-text change, or
  `test_fixtures_current` fails.
- `make api` — FastAPI dev server on :8000 (`FSM_LLM_MODE=replay` needs no key).
- `make app` — build the frontend, then serve it and the API together on :8000 (`PORT=` overrides;
  `FSM_LLM_MODE=replay` as usual): the one-command run.
- `make web` — Vite dev server on :5173 (proxies `/api` to :8000); `make dev` runs API + web together.
- `make web-lint` (tsc + eslint), `make web-test` (vitest, offline), `make web-build` — the frontend checks.
- `make eval-offline` — eval scorer + pipeline tests, gold cross-checks on `var/fsm.db`, and an
  **oracle** run (reference SQL through the real workflow; must be 100%). Free, ≈1 min.
- `make eval EVAL_YES=1` (or `ARGS="--max-cost 5"`) — **live** model eval on Sonnet / Opus / Haiku
  5.5; needs `ANTHROPIC_API_KEY`, prints a cost estimate (≈ $6.90 upper) and spends money.
  Reports land in `evals/results/<stamp>-<mode>/` (git-ignored). See `evals/agent-guide.md`.
- CI: `.github/workflows/ci.yml` runs `make setup`, both lints, both test suites, the web build and
  `make eval-offline` on every push (no key needed). Keep it in step when a check is added.
- `node scripts/check-guides.mjs` — guides reviewed for every changed directory
  (`--strict` exits 1, for CI; `--range=main..HEAD` for a branch).
- `node scripts/capped.mjs <seconds> -- <cmd>` — run any long command with a hard time cap
  (kills the process group, exits 124). Wrap full test suites and eval runs in it.
- `node scripts/worktree-setup.mjs` — a helper agent's first command in a fresh worktree (sets
  the `merge=ours` driver; it links `node_modules` only for JS projects, so for Python it does not
  create a virtualenv — see Conventions).

## Architecture

Take-home challenge (brief: `INTERVIEW_BRIEF.md`; the write-up is `README.md`): a GenAI assistant that helps a Fraud Success Manager
explore transaction data in natural language (NL → SQL), find fraud patterns, and turn them into
**rules** — a SQL `WHERE` clause over `transactions`. Deliverables: the prototype, an evaluation
suite (offline + online metrics), and a README justifying the design and LLM-risk mitigations.

Current state: the Python backend exists — core package `src/fsm_assistant/` and FastAPI
layer `src/fsm_assistant/api/`, tested offline in replay mode — and a React frontend in
`frontend/` (Explore, Rules, Evals) built against it. The key is in the git-ignored `.env` (2026-12-06):
the first live eval ran then, Sonnet 5.5 stays the default, and the keyless demo set is recorded
from it (`make record-demo`). Live runs spend the user's money: ask before each one.

Decided shape (2026-12-05, see `TODO.md`):

- **Core package** (no web code): schema context, NL→SQL, SQL guard, read-only executor, rule
  scoring. Everything else calls it.
- **Workflow, not an agent**: on the Claude Messages API — generate SQL (structured output) →
  validate → run read-only → at most 2 repair attempts with the error → summarise.
- **SQL guard, in layers**: read-only URI + `PRAGMA query_only`, sqlglot parse to exactly one
  SELECT, table/column allowlist from the schema, forced LIMIT, time cap.
- **Database**: queries run on an indexed working copy built by `make setup`, never on
  `data/data.db` itself.
- **API**: FastAPI over the core package. **UI**: React app (`frontend/`) calling the API.
- **Evals** (`evals/`): gold NL→SQL set scored by result-set match; rules scored on a time split
  (find on Jan–Jul, test on Aug–Oct); a model comparison across Sonnet / Opus / Haiku 5.5;
  oracle mode exercises the whole pipeline offline.

## Conventions

- **Before every commit to main (and every merge): run `/simplify`, then `/code-review`, fix what they find, then commit**
  (the user's standing rule, 2026-12-05). `/code-review` always runs in a **new agent** — a fresh
  subagent given only the review target (branch, range or files), never the implementer's own
  context, a fork or the implementing session itself. The main session reviews a helper branch's
  diff this way before merging it; a helper runs `/simplify` itself and leaves the review to the
  main session.
- Python 3.12 with **uv** (`pyproject.toml`, `uv.lock`, src layout), **ruff** (line length
  100), **pytest**; a `Makefile` with `setup`, `api`, `test`, `lint`, `format`, `fixtures`, `eval`, `eval-offline`.
  Run Python through `uv run …`.
- **The core package imports no web framework**; FastAPI lives only in `fsm_assistant.api`.
- Configuration is `FSM_*` environment variables (see `.env.example`); `Settings.from_env()`
  reads them, tests construct `Settings(...)` directly.
- **Prompt text is part of the replay key**: change a prompt or the schema description → run
  `make fixtures` and (with the user's OK, it costs money) `make record-demo ARGS=--fresh`, and
  commit the regenerated `tests/fixtures/llm/*.json` and `tests/fixtures/llm_demo/*.json` in the
  same commit.
- Generated SQL runs against the database **read-only** (see `data/agent-guide.md`) — never let
  the LLM write to `data/data.db`.
- LLM: **Claude Sonnet 5.5** (`claude-sonnet-5-5`) by default, switchable by env var; the API key
  comes from a git-ignored `.env` (`.env.example` committed); a replay mode plays back recorded
  responses so tests and a demo need no key.
- **Long or capped jobs save as they go**: any runner under a time or cost cap writes each
  finished result to disk when it finishes and can resume; a cap or one failure never throws away
  finished work (the user's rule, 2026-12-06; `evals/run.py` is the example).
- Tests never reach the network: LLM calls in tests use recorded/fake responses; live-model
  evals are a separate, explicitly-run suite.
