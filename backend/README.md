# Agent Platform Backend

FastAPI backend cho dynamic Deep Agents, A2A, AG-UI, A2UI, MCP và durable LangGraph runtime.

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
alembic upgrade head
uvicorn agent_platform.main:app --reload
```

## Security

- `AUTH_MODE=local`: Argon2 local users + JWT.
- `AUTH_MODE=oidc`: xác minh external bearer token qua issuer/audience/JWKS.
- `AUTH_MODE=hybrid`: chấp nhận local JWT và OIDC bearer token.
- `ALLOW_LEGACY_ADMIN_KEY=false` mặc định.
- Access token ngắn hạn; refresh token rotation được lưu trong PostgreSQL.
- Login rate limiter dùng Redis.

## Persistence

| Dữ liệu | Backend |
|---|---|
| Users, refresh sessions, audit logs | PostgreSQL |
| LangGraph checkpoint/state | PostgreSQL |
| LangGraph long-term Store | PostgreSQL |
| A2A task/history/artifacts | PostgreSQL |
| Active run, commands, queues, events, locks | Redis |
| Agent/MCP/A2A definitions | Atomic JSON files trên persistent volume |

## Migration

Production:

```bash
alembic upgrade head
```

Không bật `SECURITY_AUTO_CREATE_TABLES` trong production. API replicas chỉ kiểm tra kết nối; migration phải chạy như deployment job riêng.

## Tests

```bash
ruff check src tests test_support migrations
pytest -q tests/unit
```

Live stack từ project root:

```bash
make integration
```
