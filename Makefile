.PHONY: setup db api test lint format fixtures eval

# Install dependencies and build the indexed working copy of the database (var/fsm.db).
setup:
	uv sync
	uv run python scripts/build_working_db.py

# Rebuild the working database even if it looks up to date.
db:
	uv run python scripts/build_working_db.py --force

# FastAPI dev server on http://localhost:8000 (reads .env; FSM_LLM_MODE=replay needs no key).
api:
	uv run uvicorn fsm_assistant.api.app:app --reload --port 8000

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
