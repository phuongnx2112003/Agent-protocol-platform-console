.PHONY: up down logs backend-test frontend-test frontend-build check

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f api admin-web

backend-test:
	cd backend && pytest -q && ruff check src tests

frontend-test:
	cd frontend && npm run lint && npm test

frontend-build:
	cd frontend && npm run build

check: backend-test frontend-test frontend-build
