.PHONY: help start stop restart status logs api health setup format lint test test-cov inspect-db gradio clean

# Default target
help: ## Show this help message
	@echo "Available commands:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

# Service management
start: ## Start all services
	docker compose up --build -d

stop: ## Stop all services
	docker compose down

restart: ## Restart all services
	docker compose restart

status: ## Show service status
	docker compose ps

logs: ## Show service logs
	docker compose logs -f

# The image holds its own copy of src/ and .env is read when the container is
# created, so both a code change and a .env change need a new container.
# --force-recreate replaces it even when Compose sees no change.
# The health wait, curl calls included, is bounded by API_WAIT seconds.
API_WAIT ?= 120
api: ## Rebuild and recreate the API after a code or .env change, then show its health
	docker compose up -d --build --force-recreate api
	@echo "Waiting for the API (up to $(API_WAIT) s)..."
	@deadline=$$(( $$(date +%s) + $(API_WAIT) )); ok=; \
	while left=$$(( deadline - $$(date +%s) )); [ $$left -gt 0 ]; do \
		response=$$(curl -sf --max-time $$left http://localhost:8000/api/v1/health) && { ok=1; break; }; \
		left=$$(( deadline - $$(date +%s) )); [ $$left -gt 0 ] && sleep $$(( left < 2 ? left : 2 )); \
	done; \
	[ -n "$$ok" ] && printf '%s\n' "$$response" | jq . || { echo "API not responding: docker compose logs api --tail=50"; exit 1; }

# Health checks
health: ## Check all services health
	@echo "Checking service health..."
	@curl -s http://localhost:8000/api/v1/health | jq . || echo "API not responding"
	@curl -s http://localhost:9200/_cluster/health | jq . || echo "OpenSearch not responding"
	@curl -s http://localhost:8080/health | jq . || echo "Airflow not responding"
	@curl -s http://localhost:11434/api/version | jq . || echo "Ollama not responding"
	@curl -s http://localhost:3001/api/public/health | jq || echo "Langfuse not responding"

# Development
setup: ## Install Python dependencies
	uv sync

format: ## Format code
	uv run ruff format

lint: ## Lint and type check
	uv run ruff check --fix
	uv run mypy src/

test: ## Run tests
	uv run pytest

test-cov: ## Run tests with coverage
	uv run pytest --cov=src --cov-report=html

inspect-db: ## Inspect papers in Postgres from the host
	POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
	uv run python tools/inspect_db.py $(ARGS)

gradio: ## Launch the Gradio demo
	uv run python gradio_launcher.py

# Cleanup
clean: ## Remove this project's containers and volumes
	docker compose down -v