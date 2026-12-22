# .PHONY lists targets that are commands, not files, so `make` always runs them.
.PHONY: help setup db-up db-down db-reset load-data profiles alerts guidance \
        mcp-transactions mcp-check mcp-screening mcp-guidance api ui up dry-run run \
        test test-db lint format eval-sample eval-dev eval-final clean

# ?= sets PY only if it is not set already. Override it to use the virtual env:
# make test PY=.venv/bin/python
PY ?= python

# `make help` lists every target that has a "## description" after it. That text is both the
# help message and the comment for each target below.
help: ## Show the available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

setup: ## Install the package and every extra in editable mode
	$(PY) -m pip install -e ".[all]"

# ---------- Database ----------
db-up: ## Start Postgres with pgvector (schemas and roles are created on first start)
	docker compose up -d db

db-down: ## Stop all containers
	docker compose down

db-reset: ## Delete the database volume and start fresh
	docker compose down -v && docker compose up -d db

# ---------- Data (week 1) ----------
load-data: ## Load IBM HI-Small into Postgres; labels go to the eval schema only
	$(PY) scripts/load_ibm_data.py --trans data/raw/HI-Small_Trans.csv --patterns data/raw/HI-Small_Patterns.txt

profiles: ## Generate synthetic customer profiles and the watchlist
	$(PY) scripts/generate_profiles.py

alerts: ## Build the 60 dev alerts and 150 held-out final alerts
	$(PY) scripts/build_alerts.py --dev 60 --final 150

guidance: ## Fetch, chunk and embed FINTRAC guidance into pgvector
	$(PY) scripts/ingest_guidance.py

# ---------- Services ----------
mcp-transactions: ## Run the transactions MCP server on :8101
	$(PY) -m copilot.mcp_servers.transactions_server

mcp-check: ## Call and time every transactions tool (needs make mcp-transactions running)
	$(PY) scripts/check_mcp_transactions.py

mcp-screening: ## Run the screening MCP server on :8102
	$(PY) -m copilot.mcp_servers.screening_server

mcp-guidance: ## Run the guidance MCP server on :8103
	$(PY) -m copilot.mcp_servers.guidance_server

api: ## Run the FastAPI backend on :8000
	$(PY) -m uvicorn copilot.api.main:app --reload --port 8000

ui: ## Run the Streamlit UI on :8501
	$(PY) -m streamlit run ui/streamlit_app.py

up: ## Run everything in Docker (database, MCP servers, API, UI)
	docker compose --profile app up --build

# ---------- Development ----------
dry-run: ## Run one investigation with fake agents: no API key or database needed
	$(PY) -m copilot.cli dry-run

run: ## Run one database alert with the agents in REAL_AGENTS, e.g. make run ALERT=DEV-001
	$(PY) -m copilot.cli run $(ALERT)

test: ## Run the unit tests (database tests skip unless DATABASE_URL is set)
	$(PY) -m pytest -q

test-db: ## Run only the database tests against the local Postgres
	$(PY) -m pytest -q -m db

lint: ## Check style and formatting
	$(PY) -m ruff check . && $(PY) -m ruff format --check .

format: ## Fix style and formatting
	$(PY) -m ruff format . && $(PY) -m ruff check --fix .

# ---------- Evaluation (week 4) ----------
eval-sample: ## Run the eval harness on the bundled sample with fake agents (what CI runs)
	$(PY) -m evals.run_evals --split sample --dry-run

eval-dev: ## Run the 60 development alerts with real agents
	$(PY) -m evals.run_evals --split dev --real all

eval-final: ## Run the 150 held-out alerts once, before publishing results
	$(PY) -m evals.run_evals --split final --real all

clean: ## Remove caches and build artifacts
	rm -rf .pytest_cache .ruff_cache build dist *.egg-info
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
