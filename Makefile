.PHONY: up dev down logs migrate backend-test frontend-test frontend-build check integration clean

up:
	docker compose up --build

dev:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build api-dev frontend-dev

down:
	docker compose down

logs:
	docker compose logs -f api admin-web

migrate:
	docker compose run --rm migrate

backend-test:
	cd backend && ruff check src tests test_support migrations && pytest -q

frontend-test:
	cd frontend && npm run lint && npm run test

frontend-build:
	cd frontend && npm run build

check: backend-test frontend-test frontend-build

integration:
	set -e; \
	trap 'docker compose -f docker-compose.integration.yml down -v --remove-orphans' EXIT; \
	docker compose -f docker-compose.integration.yml down -v --remove-orphans; \
	docker compose -f docker-compose.integration.yml up -d --build redis-test postgres-test fake-llm migrate-test api-test; \
	docker compose -f docker-compose.integration.yml run --rm integration-tests

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name .pytest_cache -prune -exec rm -rf {} +
	rm -rf frontend/dist frontend/node_modules
	rm -f frontend/*.tsbuildinfo
