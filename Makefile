PORT ?= 8000

.PHONY: setup db api app web web-build web-test web-lint dev test lint format fixtures record-demo eval eval-offline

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

# Re-author the test replay fixtures (tests/fixtures/llm/) after any prompt or schema-text change.
fixtures:
	uv run python tests/fixtures/author_llm_fixtures.py

# Record the keyless demo set from the real model (needs ANTHROPIC_API_KEY; about $0.25). After a
# prompt or schema-text change, re-run with ARGS=--fresh: old recordings no longer match.
record-demo:
	node scripts/capped.mjs 1800 -- uv run python tests/fixtures/record_demo.py $(ARGS)

# Live model eval (spends money): gold set + rule insights on Sonnet / Opus / Haiku 5.5.
# Needs ANTHROPIC_API_KEY and consent: `make eval EVAL_YES=1`, or ARGS="--max-cost 5".
# Other runner flags go in ARGS, e.g. ARGS="--models claude-sonnet-5-5 --only fraud_rates".
eval:
	@if [ "$(EVAL_YES)" != "1" ] && ! echo "$(ARGS)" | grep -qE -- '--yes|--max-cost'; then \
		echo "make eval calls the Claude API and spends money. Run: make eval EVAL_YES=1 (or ARGS=\"--max-cost 5\")."; exit 2; fi
	EVAL_YES=$(EVAL_YES) node scripts/capped.mjs 3600 -- uv run python -m evals.run --mode live $(ARGS)

# Offline eval: scorer + pipeline tests, gold cross-checks on var/fsm.db, then an oracle run
# (reference SQL through the real workflow; must be 100%). No network, no cost.
eval-offline:
	node scripts/capped.mjs 300 -- uv run pytest tests/test_evals_scorer.py tests/test_evals_run.py
	node scripts/capped.mjs 600 -- uv run python -m evals.check_gold
	node scripts/capped.mjs 900 -- uv run python -m evals.run --mode oracle $(ARGS)
