# `scripts/` — repo tooling

Node scripts copied from the global `~/.claude/scripts/` by `/repo-docs-setup` so the rules'
tooling travels with the repo. They need Node 18+ only; no packages.

| File | What |
|---|---|
| `check-guides.mjs` | Flags changed directories whose `agent-guide.md` wasn't touched. Advisory; `--strict` for CI, `--range=a..b` for a branch. Optional `.agent-guides.json` `{"ignore": [...]}` |
| `capped.mjs` | `node scripts/capped.mjs <seconds> -- <cmd>`: runs a command with a hard cap, kills the whole process group, exits 124 on timeout (macOS has no `timeout`) |
| `worktree-setup.mjs` | First command in a helper's worktree: sets the git `merge.ours` driver and links `node_modules` for JS projects. Does nothing for Python envs |

## Things to know before editing

- These are copies; improvements belong in `~/.claude/scripts/` too, or the repo copy drifts.
- `check-guides.mjs` counts `.py` and `.sql` as code, so `data/schema.sql` edits want the `data/`
  guide touched.

## Known issues

- `worktree-setup.mjs` doesn't set up a Python virtualenv; a helper needs its own
  `uv sync` (or equivalent) once Python tooling is chosen.

## Post-mortems

None yet.
