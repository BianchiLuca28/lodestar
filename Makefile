.DEFAULT_GOAL := help

BACKEND := backend
FRONTEND := frontend
RELAY := infra/relay
CONFIG ?= config
DATA ?= data
KNOWLEDGE ?= knowledge

.PHONY: help dev start stop logs test test-backend test-frontend test-relay lint lint-backend lint-frontend lint-relay gen-api fake-ledger bank-samples inspect-xlsx eval eval-receipts receipt-samples eval-gen-private migrate import import-planned demo dev-demo backup restore index-knowledge deploy-relay relay-webhook

# Recipes run under cmd.exe when make is started from PowerShell or cmd: keep them to
# plain commands (no `VAR=value command`, no rm or cp); use Python for the rest.

help: ## List every target
	@uv run --no-project python -X utf8 -c "import re; [print(f'  {m[1]:<14} {m[2]}') for m in re.finditer(r'^([a-z-]+):.*?## (.*)$$', open('Makefile', encoding='utf-8').read(), re.M)]"

dev: ## Build and start the stack in Docker, in this terminal (UI on http://127.0.0.1:8080; Ctrl+C stops it)
	docker compose up --build

start: ## Build and start Lodestar in the background, for daily use; Docker restarts it after a reboot
	docker compose up -d --build

stop: ## Stop Lodestar (your data stays in data/)
	docker compose down

logs: ## Follow the backend's log (Ctrl+C stops following, not the app)
	docker compose logs -f backend

test: test-backend test-frontend test-relay ## Run all tests

test-backend: ## Run backend tests (pytest)
	cd $(BACKEND) && uv run pytest

test-frontend: ## Run frontend tests (Vitest)
	cd $(FRONTEND) && pnpm test

test-relay: ## Run the Telegram relay's tests (pytest, no AWS)
	cd $(RELAY) && uv run pytest

lint: lint-backend lint-frontend lint-relay ## Run every linter and type check

lint-backend: ## Ruff lint and format check, mypy (strict on domain/)
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check . && uv run mypy

lint-frontend: ## ESLint and tsc
	cd $(FRONTEND) && pnpm lint && pnpm typecheck

lint-relay: ## Ruff and strict mypy on the Telegram relay, cfn-lint on its SAM template
	cd $(RELAY) && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run cfn-lint ../template.yaml

gen-api: ## Regenerate frontend API types from the backend OpenAPI schema
	cd $(FRONTEND) && pnpm gen:api

fake-ledger: ## Regenerate config.example/ledger.csv (seeded, deterministic)
	cd $(BACKEND) && uv run python scripts/gen_fake_ledger.py

bank-samples: ## Regenerate the synthetic bank exports in config.example/bank/ (seeded, deterministic)
	cd $(BACKEND) && uv run python scripts/gen_bank_samples.py

inspect-xlsx: ## Print a bank export's structure (sheets, header, column types), never its values: FILE=path
	cd $(BACKEND) && uv run python -m lodestar.jobs.inspect_xlsx "$(abspath $(FILE))"

eval: ## Run an eval set: parsing by default; ARGS="--task bank|plan|knowledge|chat|interview|digest", --live, --compare
	cd $(BACKEND) && uv run python -m lodestar.ai.evals.runner $(ARGS)

eval-receipts: ## Run the receipt eval set: OCR model then parse model (ARGS=--private, --label-private, --vision NAME)
	cd $(BACKEND) && uv run python -m lodestar.ai.evals.receipts $(ARGS)

receipt-samples: ## Regenerate the synthetic receipts, invoices and bills in evals/datasets/receipts/
	cd $(BACKEND) && uv run python scripts/gen_receipts.py

eval-gen-private: ## Draft ~100 private eval cases from your real ledger (you review them)
	cd $(BACKEND) && uv run python -m lodestar.ai.evals.gen_private $(ARGS)

migrate: ## Apply database migrations to data/lodestar.db (also runs at startup)
	cd $(BACKEND) && uv run python -c "import os; os.environ['LODESTAR_DATA_DIR'] = '../data'; from pathlib import Path; from lodestar.adapters.db.engine import migrate; migrate(Path('../data/lodestar.db'))"

import: ## One-time import: make import FILE=path.csv [ARGS=--dry-run] [CONFIG=config DATA=data]
	cd $(BACKEND) && uv run python -m lodestar.jobs.initial_import "$(abspath $(FILE))" --config "$(abspath $(CONFIG))" --data "$(abspath $(DATA))" $(ARGS)

import-planned: ## One-time load of planned expenses: make import-planned FILE=path.csv [DATA=data]
	cd $(BACKEND) && uv run python -m lodestar.jobs.planned_import "$(abspath $(FILE))" --data "$(abspath $(DATA))"

demo: ## Rebuild data-demo/ from the fake persona (config.example + ledger.csv + planned_expenses.csv), in Docker
	docker compose --env-file demo.env run --rm --build backend python -c "import shutil, pathlib; [shutil.rmtree(p) if p.is_dir() else p.unlink() for p in pathlib.Path('/app/data').iterdir()]"
	docker compose --env-file demo.env run --rm backend python -m lodestar.jobs.initial_import /app/config/ledger.csv --config /app/config --data /app/data
	docker compose --env-file demo.env run --rm backend python -m lodestar.jobs.planned_import /app/config/planned_expenses.csv --data /app/data

dev-demo: ## Run the stack on the fake persona (run `make demo` first), Telegram off; UI on http://127.0.0.1:8080
	docker compose --env-file demo.env up --build

backup: ## Back up the database now into the folder from settings.yaml (the app also does it daily)
	cd $(BACKEND) && uv run python -m lodestar.jobs.backup now --config "$(abspath $(CONFIG))" --data "$(abspath $(DATA))"

restore: ## Restore a backup: make restore FILE=data/backups/lodestar-YYYYMMDD-HHMMSS.db (stop the app first)
	cd $(BACKEND) && uv run python -m lodestar.jobs.backup restore "$(abspath $(FILE))" --data "$(abspath $(DATA))"

index-knowledge: ## Index the course material in knowledge/ now (the app also does it hourly); needs Ollama
	cd $(BACKEND) && uv run python -m lodestar.jobs.knowledge --config "$(abspath $(CONFIG))" --data "$(abspath $(DATA))" --knowledge "$(abspath $(KNOWLEDGE))"

deploy-relay: ## Deploy the Telegram relay to AWS (SAM; set AWS_PROFILE). ONLY with the user's OK: creates AWS resources (≈ €0/month)
	cd infra && uvx --python 3.12 --from aws-sam-cli sam deploy

relay-webhook: ## Point Telegram at the relay (MODE=relay) or back to polling (MODE=polling); reads .env in the backend container
	docker compose run --rm --no-deps backend python -m lodestar.jobs.relay_webhook $(MODE)
