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
| [scripts](scripts/agent-guide.md) | Repo tooling: guide check, capped runner, worktree setup |

## The canonical design

There is no user interface yet, so there is no canonical design. **When the first UI lands**
(web frontend, Streamlit/Gradio app, rich TUI), run `/repo-docs-setup` again to create
`design/canonical/`, install `check-design`, and add the canonical-design section here.

## Checks

- `node scripts/check-guides.mjs` — guides reviewed for every changed directory
  (`--strict` exits 1, for CI; `--range=main..HEAD` for a branch).
- `node scripts/capped.mjs <seconds> -- <cmd>` — run any long command with a hard time cap
  (kills the process group, exits 124). Wrap full test suites and eval runs in it.
- `node scripts/worktree-setup.mjs` — a helper agent's first command in a fresh worktree (sets
  the `merge=ours` driver; it links `node_modules` only for JS projects, so for Python it does not
  create a virtualenv — see Conventions).

## Architecture

Take-home challenge (see `README.md`): a GenAI assistant that helps a Fraud Success Manager
explore transaction data in natural language (NL → SQL), find fraud patterns, and turn them into
**rules** — a SQL `WHERE` clause over `transactions`. Deliverables: the prototype, an evaluation
suite (offline + online metrics), and a README justifying the design and LLM-risk mitigations.

Current state: only the provided data (`data/`). No application code yet.

## Conventions

- Python. Choose and record the tooling (uv/poetry/pip) here when the project is scaffolded.
- Generated SQL runs against the database **read-only** (see `data/agent-guide.md`) — never let
  the LLM write to `data/data.db`.
- Default to the latest Claude models for LLM calls.
- Tests never reach the network: LLM calls in tests use recorded/fake responses; live-model
  evals are a separate, explicitly-run suite.
