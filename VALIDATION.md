# Validation Report

## Đã chạy trong môi trường build

### Backend

```text
ruff check src tests test_support migrations: passed
python -m compileall src tests test_support migrations: passed
focused security/configuration unit tests: 10 passed
```

Các focused tests gồm:

- JWT encode/decode và token type;
- RBAC permission matrix;
- configuration atomic save/delete;
- duplicate detection O(n);
- Redis login rate limiter.

Full unit suite không được chạy hoàn chỉnh trong environment đóng gói vì global Python environment thiếu một số transitive dependency của A2A/LangChain. Project `pyproject.toml`, Dockerfile và CI cài dependency trong môi trường sạch trước khi chạy toàn suite.

### Frontend

```text
TypeScript production build: passed
ESLint: passed
Vitest: 3 files / 6 tests passed
npm audit --omit=dev: 0 vulnerabilities
```

Các test kiểm tra auth store memory-only, API refresh/retry và A2UI rendering helpers.

## Chưa chạy trong môi trường build

Docker executable không có trong môi trường đóng gói, nên chưa thể chạy trực tiếp:

```bash
docker compose -f docker-compose.integration.yml up --build \
  --abort-on-container-exit --exit-code-from integration-tests
```

Project đã cung cấp live integration stack và GitHub Actions workflow để chạy bước này trên máy/CI có Docker.

Live integration test bao phủ:

- Alembic migration;
- PostgreSQL identity/audit/checkpoint/task store;
- Redis lock/queue/event stream;
- bootstrap admin login;
- viewer bị từ chối ghi agent;
- admin CRUD AgentDefinition;
- audit record;
- metrics bằng JWT và scraper token;
- fake OpenAI-compatible LLM;
- LangGraph worker run;
- SSE answer stream.

## Không tuyên bố

Bản source không tuyên bố đã kiểm chứng end-to-end với mọi model provider, IdP OIDC, remote MCP server hay remote A2A agent. Các adapter, configuration và test seams đã có sẵn, nhưng từng deployment cần chạy staging tests với dịch vụ thật của chính môi trường đó.
