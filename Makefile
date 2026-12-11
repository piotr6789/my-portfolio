.DEFAULT_GOAL := help
BACKEND := backend
COMPOSE := docker compose -f deploy/docker-compose.yml
# the host user on Linux/macOS only; on Windows the container keeps the image's user (see deploy.sh)
ifneq ($(OS),Windows_NT)
export MYPORTFOLIO_UID ?= $(shell id -u)
export MYPORTFOLIO_GID ?= $(shell id -g)
endif

PYTHON3 ?= python3

.PHONY: privacy-check help install lint format typecheck test test-quick coverage-domain check run \
        docker-build docker-up docker-down backup backup-verify deploy demo-snapshot demo-summary hooks

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## Install backend dependencies
	cd $(BACKEND) && uv sync

lint: ## Ruff lint + format check
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check .

format: ## Auto-fix lint issues and format
	cd $(BACKEND) && uv run ruff check . --fix && uv run ruff format .

typecheck: ## mypy --strict
	cd $(BACKEND) && uv run mypy

test: ## Full test suite with coverage gate
	cd $(BACKEND) && uv run pytest

test-quick: ## Skip slow tests, no coverage
	cd $(BACKEND) && uv run pytest -m "not slow" --no-cov -q

coverage-domain: ## Domain and importers must stay >= 95% covered
	cd $(BACKEND) && uv run coverage report --include="*/myportfolio/domain/*,*/myportfolio/importers/*" --fail-under=95

privacy-check: ## Block real financial/personal data from being committed
	$(PYTHON3) scripts/privacy_check.py

check: privacy-check lint typecheck test coverage-domain ## Everything CI runs; run before every commit

run: ## Run the API locally with reload (http://localhost:8000)
	cd $(BACKEND) && MYPORTFOLIO_LOG_JSON=false uv run uvicorn --factory myportfolio.main:create_app --reload

docker-build: ## Build the application image
	$(COMPOSE) build

docker-up: ## Start the app in Docker, real mode (http://localhost:8010)
	$(COMPOSE) up -d --build --wait

docker-down: ## Stop the stack
	$(COMPOSE) down

backup: ## Verified backup of data/ (database + statements); also done daily by the app
	cd $(BACKEND) && uv run python ../scripts/backup.py create --data ../data

backup-verify: ## Restore the newest backup into a temp folder and check it
	cd $(BACKEND) && uv run python ../scripts/backup.py verify --data ../data

deploy: ## Health-gated deploy with rollback and old image cleanup (same script CI uses)
	./scripts/deploy.sh

demo-snapshot: ## Refresh the demo market snapshot (needs API keys in .env; mind the EODHD daily limit)
	cd $(BACKEND) && uv run python ../scripts/fetch_demo_snapshot.py

demo-summary: ## Print the synthetic demo ledger summary
	cd $(BACKEND) && uv run python -m myportfolio.demo

hooks: ## Install git pre-commit hooks
	cd $(BACKEND) && uv run pre-commit install --config ../.pre-commit-config.yaml
