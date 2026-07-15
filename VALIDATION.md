# Validation report

Validated on 2026-07-15.

## Backend

```text
ruff check src tests
All checks passed

pytest -q
19 passed, 5 skipped

python -m compileall -q src tests
passed
```

The skipped tests depend on protocol/runtime packages or external services that
were not available in the packaging environment.

## Frontend

```text
npm run lint
passed

npm test
1 test file, 3 tests passed

npm run build
Vite production build passed

npm audit --omit=dev
0 vulnerabilities reported
```

## Compose

`docker` was not available in the packaging environment, so images were not
built end-to-end. `docker-compose.yml` was parsed successfully as YAML and
contains the expected `redis`, `postgres`, `api`, and `admin-web` services.

## Not executed

- Real Redis/PostgreSQL integration.
- Real LLM streaming.
- Real MCP server discovery/tool execution.
- A2A remote-agent exchange.
- Browser end-to-end automation.
- Docker image build and health checks.
