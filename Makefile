PORT ?= 8000

.PHONY: setup db api app web web-build web-test web-lint dev test lint format fixtures eval

# Install dependencies and build the indexed working copy of the database (var/fsm.db).
setup:
	uv sync
	uv run python scripts/build_working_db.py
	@# In a helper worktree node_modules is a symlink to the main checkout's: npm ci would wipe the shared install.
	@if [ -L frontend/node_modules ]; then echo 'frontend/node_modules is linked to the main checkout: skipping npm ci'; else npm --prefix frontend ci; fi

# Rebuild the working database even if it looks up to date.
db:
	uv run python scripts/build_working_db.py --force

# FastAPI dev server on http://localhost:8000 (reads .env; FSM_LLM_MODE=replay needs no key).
api:
	uv run uvicorn fsm_assistant.api.app:app --reload --port 8000

# One command: build the frontend, then serve it and the API from http://localhost:$(PORT)
# (FSM_LLM_MODE=replay for a demo without a key). No reload; rerun after frontend changes.
app: web-build
	uv run uvicorn fsm_assistant.api.app:app --port $(PORT)

# React app (frontend/): Vite dev server on http://localhost:5173, proxying /api to :8000.
web:
	npm --prefix frontend run dev

web-build:
	node scripts/capped.mjs 300 -- npm --prefix frontend run build

web-test:
	node scripts/capped.mjs 300 -- npm --prefix frontend test

web-lint:
	node scripts/capped.mjs 120 -- npm --prefix frontend run typecheck
	node scripts/capped.mjs 120 -- npm --prefix frontend run lint

# API and web app together (Ctrl-C stops both). FSM_LLM_MODE=replay for a demo without a key.
dev:
	$(MAKE) -j2 api web

test:
	node scripts/capped.mjs 300 -- uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

# Re-author the replay fixtures in tests/fixtures/llm/ after any prompt or schema-text change.
fixtures:
	uv run python tests/fixtures/author_llm_fixtures.py

eval:
	@echo "The evaluation suite is not built yet (see TODO.md)."; exit 1
