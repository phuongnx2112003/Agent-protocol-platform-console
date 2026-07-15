# Agent Protocol Platform Console

Monorepo gồm:

- `backend/`: FastAPI, LangGraph/Deep Agents, Redis, PostgreSQL, A2A, AG-UI và A2UI.
- `frontend/`: React/TypeScript administration console.

## Chức năng quản trị

- Dashboard trạng thái backend và protocol.
- Danh sách mọi agent definition, kể cả version đang disabled.
- Tạo, clone version, chỉnh sửa, validate, ghi đè và xóa agent definition.
- Cấu hình toàn bộ model, prompt, tools, MCP, middleware, skills, static memory,
  backend, permissions, interrupt rules, response format và subagents.
- Quản lý MCP server allowlist.
- Quản lý A2A remote-agent allowlist.
- Quan sát capability registry và AgentDefinition JSON Schema.
- Playground hỗ trợ SSE, `merge_current`, `answer_separately`, `latest_only`,
  cancel, runtime context, event diagnostics và A2UI renderer.

## Khởi chạy bằng Docker

```bash
cp backend/.env.example backend/.env
```

Sửa tối thiểu các biến sau trong `backend/.env`:

```env
ADMIN_API_KEY=replace-with-a-long-random-value
OPENAI_API_KEY=replace-me
```

Sau đó:

```bash
docker compose up --build
```

Truy cập:

- Admin console: `http://localhost:3000`
- Backend Swagger: `http://localhost:8000/docs`
- Backend health: `http://localhost:8000/health`
- A2A application: `http://localhost:8000/a2a/`

Console yêu cầu giá trị `ADMIN_API_KEY`. Khóa chỉ được lưu trong `sessionStorage`
của trình duyệt và bị xóa khi khóa console hoặc kết thúc browser session.

## Chạy development

### Backend

```bash
cd backend
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn agent_platform.main:app --reload --port 8000
```

Windows PowerShell:

```powershell
cd backend
Copy-Item .env.example .env
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
uvicorn agent_platform.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Vite development server proxy `/api`, `/health` và `/a2a` sang backend cổng `8000`.

## API quản trị được bổ sung

Tất cả endpoint dưới đây yêu cầu header:

```http
X-Admin-Key: <ADMIN_API_KEY>
```

| Method | Endpoint | Mục đích |
|---|---|---|
| GET | `/api/v1/admin/overview` | Dashboard summary |
| GET | `/api/v1/admin/agents` | Liệt kê mọi definition/version |
| POST | `/api/v1/admin/agents/validate` | Validate candidate definition |
| PUT | `/api/v1/admin/agents/{id}/{version}` | Tạo hoặc ghi đè version |
| DELETE | `/api/v1/admin/agents/{id}/{version}` | Xóa version |
| GET/PUT | `/api/v1/admin/mcp-servers` | Quản lý MCP server file |
| GET/PUT | `/api/v1/admin/a2a-remotes` | Quản lý A2A allowlist |
| GET | `/api/v1/admin/assets` | Liệt kê skills/memory assets |
| POST | `/api/v1/admin/reload` | Reload toàn bộ registry |

### Tính an toàn của cập nhật cấu hình

Backend thực hiện:

1. Xác thực `X-Admin-Key` bằng constant-time comparison.
2. Validate Pydantic schema và toàn bộ registry references.
3. Serialize write bằng Redis distributed lock.
4. Ghi file tạm, `fsync`, sau đó `os.replace()` atomically.
5. Reload definitions và invalidate compiled-agent cache.
6. Tăng Redis configuration revision để các API worker khác tự reload.

## Kiểm tra

```bash
make check
```

Hoặc chạy riêng:

```bash
cd backend
ruff check src tests
pytest -q

cd ../frontend
npm run lint
npm test
npm run build
```

Kết quả validation khi đóng gói:

- Backend: Ruff passed; `19 passed, 5 skipped`.
- Frontend: ESLint passed; `3 passed`; production build passed.

Các integration test bị skip là những test cần external SDK/service không có trong
môi trường đóng gói. Cần chạy Docker end-to-end với Redis, PostgreSQL, LLM và MCP
server thật trước khi triển khai production.

## Lưu ý production

`X-Admin-Key` phù hợp cho internal console ban đầu. Hệ thống public hoặc multi-tenant
nên thay bằng OAuth2/OIDC, RBAC, audit log, CSRF strategy, reverse proxy TLS và
network policy. Không nhập secret value vào agent JSON; chỉ lưu tên biến môi trường
như `OPENAI_API_KEY` hoặc `INTERNAL_MCP_TOKEN`.

## Reasoning stream and durable A2A tasks

The rebuilt version supports a dedicated `ollama_native` model adapter for
Ollama-style `/api/chat` reasoning streams and provider-neutral reasoning blocks
from standard LangChain integrations. Reasoning is emitted as
`reasoning_chunk`, shown separately in the Admin Console, and transported over
AG-UI as `platform.reasoning.chunk`.

A2A task state is PostgreSQL-backed by default through the official
`DatabaseTaskStore`; LangGraph checkpoints and long-term Store data are also
PostgreSQL-backed. See
[`backend/docs/model-providers-and-durability.md`](backend/docs/model-providers-and-durability.md).
