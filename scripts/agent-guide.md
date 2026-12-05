# `scripts/` — repo tooling

Node scripts copied from the global `~/.claude/scripts/` by `/repo-docs-setup` so the rules'
tooling travels with the repo. They need Node 18+ only; no packages. Plus one Python script
for the app's data setup (`build_working_db.py`, run through `uv`).

| File | What |
|---|---|
| `check-guides.mjs` | Flags changed directories whose `agent-guide.md` wasn't touched. Advisory; `--strict` for CI, `--range=a..b` for a branch. Optional `.agent-guides.json` `{"ignore": [...]}` |
| `capped.mjs` | `node scripts/capped.mjs <seconds> -- <cmd>`: runs a command with a hard cap, kills the whole process group, exits 124 on timeout (macOS has no `timeout`) |
| `worktree-setup.mjs` | First command in a helper's worktree: sets the git `merge.ours` driver and links `node_modules` for JS projects. Does nothing for Python envs |
| `build_working_db.py` | `make setup` / `make db`: byte-copies `data/data.db` → `var/fsm.db` (or `$FSM_DB_PATH`), then opens the **copy** read-write to add indexes and `ANALYZE`. Skips when the copy is newer than the source unless `--force` |

## The working database (`build_working_db.py`)

- Indexes: `transactions(card_id, date)`, `(merchant_id)`, `(date)`, `(merchant_location_id)`,
  `cards(user_id)`, `merchants(mcc)`, `merchant_locations(merchant_id)`. `fraud_labels` already
  has its PRIMARY KEY index on `transaction_id`.
- Measured 2026-12-05 on this Mac: copy 0.0 s (APFS clone), indexes + ANALYZE 4.2 s, result
  193.7 MiB (source 97 MiB). Writes to `var/fsm.tmp` and renames, so a failed build never leaves
  a half-indexed `var/fsm.db`.
- It never opens `data/data.db` with SQLite at all — `shutil.copyfile` reads the bytes — so it
  works in the sandbox where SQLite can only open the original with `immutable=1`.

## Things to know before editing

- These are copies; improvements belong in `~/.claude/scripts/` too, or the repo copy drifts.
- `check-guides.mjs` counts `.py` and `.sql` as code, so `data/schema.sql` edits want the `data/`
  guide touched.

## Known issues

- `worktree-setup.mjs` doesn't set up a Python virtualenv; a helper runs `uv sync` (or
  `make setup`, which also builds `var/fsm.db`) in its worktree.

## Post-mortems

- **2026-12-05 — a helper committed `frontend/node_modules` as a symlink.** `worktree-setup.mjs`
  links a worktree's `node_modules` to the main checkout's. `.gitignore` had
  `frontend/node_modules/`; a trailing slash matches directories only, so the symlink (a file) was
  not ignored, `git add -A` committed it, and merging that branch replaced the main checkout's real
  `node_modules` with a link to itself (frontend checks failed with exit 194). Fix: untracked it,
  `.gitignore` now says `node_modules` (no slash: matches a file or a directory), reinstalled. Ignore
  any path a setup script may turn into a symlink without a trailing slash.
- **2026-12-05 — `make setup` in a helper worktree emptied the main checkout's `node_modules`.**
  `worktree-setup.mjs` links `frontend/node_modules` to the main checkout's; `make setup` then ran
  `npm ci`, which deletes `node_modules` contents before installing — through the link, so the
  main checkout was left with an empty folder and every frontend check failed. Fix: `make setup`
  skips `npm ci` when `frontend/node_modules` is a symlink. Never run `npm ci`/`npm install` in a
  worktree whose `node_modules` is linked.
