# Agent Protocol Platform — Production Baseline

Nền tảng quản trị và vận hành AI Agent dựa trên FastAPI, LangGraph/Deep Agents, Redis và PostgreSQL, kèm Admin Console React. Project hỗ trợ A2A, AG-UI, A2UI, MCP, dynamic agent definitions, reasoning streaming và durable execution.

Bản này tập trung xử lý các khoảng trống production quan trọng: JWT/OIDC, RBAC, audit trail, structured logging, Prometheus metrics, error codes, database migrations và live integration tests.

## Kiến trúc

```text
Browser / API client / remote agent
        │
        ├── Admin Console REST
        ├── Native SSE
        ├── AG-UI
        ├── A2UI
        └── A2A
                │
                ▼
FastAPI protocol and API adapters
        │
        ├── Authentication: local JWT / OIDC / hybrid
        ├── RBAC permission checks
        ├── Audit trail
        ├── Error envelope + request ID
        └── Prometheus metrics
                │
                ▼
Conversation coordinator + dynamic AgentProvider
        │
        ▼
LangGraph / Deep Agents worker runtime
        │
        ├── PostgreSQL: checkpoints, long-term store, A2A tasks,
        │               users, refresh sessions, audit logs
        └── Redis: commands, queues, SSE events, locks, heartbeat
```

## Những gì đã được harden

### Security and identity

- Access JWT ngắn hạn.
- Refresh token rotation qua cookie `HttpOnly`.
- Access token chỉ giữ trong memory của frontend, không lưu `localStorage` hoặc `sessionStorage`.
- Local identity bằng Argon2.
- Chế độ `local`, `oidc` hoặc `hybrid`.
- RBAC theo permission, không chỉ dựa vào tên role.
- Login rate limit qua Redis.
- Không cho vô hiệu hóa/xóa admin cuối cùng.
- Legacy `X-Admin-Key` bị tắt mặc định.
- A2A có thể bật bearer token riêng cho machine-to-machine traffic.

### Audit

Mọi thao tác thay đổi cấu hình hoặc người dùng có thể ghi:

- actor;
- role;
- action;
- resource;
- before/after payload;
- outcome;
- error code;
- request ID;
- IP và user agent;
- thời điểm thực hiện.

Audit được lưu trong PostgreSQL và có màn hình tra cứu trên Admin Console.

### Observability

- JSON structured logging.
- `X-Request-ID` xuyên request/response/log/audit.
- HTTP latency và request counter.
- Authentication success/failure metrics.
- Agent run duration, outcome và active-run gauge.
- Configuration operation/lock-contention metrics.
- Audit write metrics.
- `/metrics` nhận JWT có `metrics:read` hoặc `METRICS_BEARER_TOKEN` riêng cho Prometheus.

### Reliability

- Alembic migration chạy tách khỏi API replicas.
- PostgreSQL durable checkpointer và Store.
- A2A `DatabaseTaskStore`, không dùng `InMemoryTaskStore` trong production.
- Redis AOF và named volume.
- Agent config write dùng temporary file, `fsync` và atomic `os.replace`.
- Redis distributed lock cho config mutation.
- Config revision giúp nhiều worker tự reload.
- `_ensure_unique` dùng `collections.Counter`, độ phức tạp O(n).
- Typed application errors và error codes ổn định cho frontend.

## RBAC mặc định

| Permission | Viewer | Editor | Admin |
|---|:---:|:---:|:---:|
| Xem platform/agent/MCP/A2A | ✓ | ✓ | ✓ |
| Dùng playground | ✓ | ✓ | ✓ |
| Sửa agent/MCP/A2A |  | ✓ | ✓ |
| Reload configuration |  | ✓ | ✓ |
| Xóa agent version |  |  | ✓ |
| Quản lý người dùng |  |  | ✓ |
| Đọc audit log |  |  | ✓ |
| Đọc metrics bằng JWT |  |  | ✓ |

Role chỉ là tập permission mặc định. Backend luôn kiểm tra permission tại từng endpoint.

## Cấu trúc

```text
.
├── backend/
│   ├── configs/
│   ├── migrations/
│   ├── resources/
│   ├── src/agent_platform/
│   │   ├── api/
│   │   ├── application/
│   │   ├── bootstrap/
│   │   ├── core/
│   │   ├── infrastructure/
│   │   ├── observability/
│   │   ├── protocols/
│   │   ├── runtime/
│   │   └── security/
│   ├── test_support/
│   └── tests/
├── frontend/
├── ops/prometheus.yml.example
├── docker-compose.yml
└── docker-compose.integration.yml
```

## Khởi chạy bằng Docker

```bash
cp backend/.env.example backend/.env
```

Thay tối thiểu:

```env
JWT_SECRET_KEY=replace-with-at-least-32-random-characters
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=replace-with-a-strong-password
BOOTSTRAP_ADMIN_EMAIL=admin@example.com
OPENAI_API_KEY=your-key
METRICS_BEARER_TOKEN=replace-with-a-long-random-prometheus-token
```

Chạy:

```bash
docker compose up --build
```

Truy cập:

```text
Admin Console: http://localhost:3000
Swagger:       http://localhost:8000/docs
Liveness:      http://localhost:8000/health
Readiness:     http://localhost:8000/ready
A2A:           http://localhost:8000/a2a/
```

Migration được chạy bởi service `migrate` trước khi API khởi động.

## Chạy local

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
uvicorn agent_platform.main:app --reload
```

Frontend:

```bash
cd frontend
npm ci
npm run dev
```

## Authentication API

```text
POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
GET  /api/v1/auth/me
```

Login trả access token. Refresh token được đặt trong cookie `HttpOnly`. Frontend tự gọi refresh khi reload trang hoặc khi access token hết hạn.

## Error envelope

Backend trả lỗi nhất quán:

```json
{
  "error": {
    "code": "AUTH_FORBIDDEN",
    "message": "Permission 'agents:write' is required",
    "details": {
      "required_permission": "agents:write"
    },
    "request_id": "7db41d..."
  }
}
```

Frontend có thể xử lý riêng `401`, `403`, `404`, `409`, `422`, `429` và `503` dựa vào status cùng `error.code`.

## Metrics

Human/admin access:

```bash
curl http://localhost:8000/metrics \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

Prometheus scraper:

```bash
curl http://localhost:8000/metrics \
  -H "Authorization: Bearer $METRICS_BEARER_TOKEN"
```

Mẫu cấu hình: `ops/prometheus.yml.example`.

## Tests

Static/unit/frontend:

```bash
make check
```

Live integration stack:

```bash
make integration
```

Integration stack khởi chạy Redis, PostgreSQL, Alembic migration, API và fake OpenAI-compatible LLM. Nó kiểm tra login, RBAC, CRUD agent, audit, metrics, worker execution và SSE streaming mà không gọi model trả phí.

CI GitHub Actions chạy ba job:

- backend lint + unit tests;
- frontend lint + tests + production build;
- Docker live integration.

## Production deployment notes

- Đặt API sau TLS reverse proxy/load balancer.
- Bật `REFRESH_COOKIE_SECURE=true` khi dùng HTTPS.
- Không dùng bootstrap password làm secret lâu dài; rotate sau lần khởi tạo đầu tiên.
- Dùng managed PostgreSQL/Redis có backup và replication.
- Mount `backend/configs` trên persistent shared storage hoặc chuyển AgentDefinition sang database-backed registry nếu nhiều replicas cùng ghi.
- Không bật `ALLOW_IN_MEMORY_A2A_TASK_STORE` ngoài disposable tests.
- Các tool có side effect vẫn cần idempotency key, transaction/outbox hoặc compensating action.
- OIDC mode trong backend xác minh bearer token/JWKS; browser authorization-code flow nên do IdP-aware gateway hoặc frontend OIDC client đảm nhiệm.

## Validation status

Xem `VALIDATION.md` để biết chính xác bước nào đã chạy trong môi trường build và bước nào chỉ được cung cấp dưới dạng CI/Docker stack.
