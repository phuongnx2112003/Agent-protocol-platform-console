.PHONY: up down logs migrate backend-test frontend-test frontend-build check integration clean

up:
	docker compose up --build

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
	docker compose -f docker-compose.integration.yml up \
		--build --abort-on-container-exit --exit-code-from integration-tests
	docker compose -f docker-compose.integration.yml down -v --remove-orphans

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name .pytest_cache -prune -exec rm -rf {} +
	rm -rf frontend/dist frontend/node_modules
	rm -f frontend/*.tsbuildinfo
