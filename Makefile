.PHONY: help up down logs migrate schema lint test test-backend test-frontend

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

up: ## Start PostGIS, migration init job, Django API, Procrastinate worker, and frontend
	docker compose up --build -d

down: ## Stop all Compose services
	docker compose down

logs: ## Follow Compose logs
	docker compose logs -f

migrate: ## Run Django migrations (includes Procrastinate schema)
	docker compose run --rm migrate

schema: ## Export OpenAPI 3.1 schema and regenerate frontend TypeScript API types
	docker compose exec api python manage.py spectacular --file /tmp/openapi.yml --validate
	docker compose cp api:/tmp/openapi.yml frontend/openapi.yml
	npm --prefix frontend run api:generate

lint: ## Run backend ruff and frontend eslint + typecheck
	uv --directory backend run ruff check .
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

test-backend: ## Run backend pytest suite
	uv --directory backend run pytest

test-frontend: ## Run frontend vitest suite
	npm --prefix frontend test -- --run

test: test-backend test-frontend ## Run all test suites
