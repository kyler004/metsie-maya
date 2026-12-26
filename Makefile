.PHONY: help up up-scale down logs migrate seed schema lint audit verify-scale test test-backend test-frontend

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

up: ## Start PostGIS, migration init job, Django API, Procrastinate worker, and frontend
	docker compose up --build -d

up-scale: ## Start multi-replica stack (2 API + 2 workers behind Nginx LB)
	docker compose -f docker-compose.yml -f docker-compose.scale.yml up --build -d

down: ## Stop all Compose services
	docker compose -f docker-compose.yml -f docker-compose.scale.yml down

logs: ## Follow Compose logs
	docker compose logs -f

migrate: ## Run Django migrations (includes Procrastinate schema)
	docker compose run --rm migrate

seed: ## Idempotently seed synthetic Yaoundé pilot cities and hospitals
	docker compose exec api python manage.py seed_yaounde

schema: ## Export OpenAPI 3.1 schema and regenerate frontend TypeScript API types
	docker compose exec api python manage.py spectacular --file /tmp/openapi.yml --validate
	docker compose cp api:/tmp/openapi.yml frontend/openapi.yml
	npm --prefix frontend run api:generate

lint: ## Run backend ruff and frontend eslint + typecheck
	uv --directory backend run ruff check .
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

audit: ## Run static scalability & container-hardening audit
	python3 scripts/audit_scalability.py

verify-scale: ## Run 25,000-row PostGIS EXPLAIN (ANALYZE, BUFFERS) benchmark
	uv --directory backend run python scripts/verify_postgis_scale.py

test-backend: ## Run backend pytest suite
	uv --directory backend run pytest

test-frontend: ## Run frontend vitest suite
	npm --prefix frontend test -- --run

test: test-backend test-frontend ## Run all test suites
