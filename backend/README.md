# Agent Protocol Platform

A production-oriented Python foundation for building configurable Deep Agents
with durable execution and protocol adapters for **A2A**, **AG-UI** and
**A2UI v0.9.1**.

## Capabilities

- LangGraph PostgreSQL checkpoints and graceful `RunControl` steering.
- Message policies: `merge_current`, `answer_separately`, `latest_only`, `auto`.
- Versioned JSON definitions exposing the full Deep Agents configuration: model,
  native/MCP tools, middleware, subagents, skills, memory, permissions, backend,
  interrupts, structured output, schemas, checkpointer, store and cache.
- Protected hot reload of agent definitions for new runs.
- A2A server plus outbound delegation to allowlisted remote agents.
- AG-UI `RunAgentInput` endpoint and standard SSE event encoding.
- A2UI v0.9.1 envelopes, trusted catalogs, surface lifecycle validation and
  client action return flow over AG-UI or native HTTP.
- Redis control plane: active runs, distributed locks, command streams, FIFO
  turns, heartbeat and replayable events.
- PostgreSQL data plane: durable LangGraph checkpoints and branches.

## Architecture

```text
Client / Remote Agent
├── Native REST + replayable SSE
├── AG-UI RunAgentInput + event stream
├── A2A Agent Card + JSON-RPC
└── A2UI declarative UI and actions
                │
                ▼
Protocol adapters
                │
                ▼
ConversationCoordinator + MessagePolicyResolver
                │
                ▼
Dynamic AgentProvider
├── versioned agent definitions
├── native ToolRegistry + MCP tool provider
├── middleware and component registries
├── inline/compiled/async subagents
├── skills, memory and backend policy
└── compiled-agent cache
                │
                ▼
WorkerRuntime + RunControl
├── graceful drain
├── checkpoint fork
└── one foreground run per thread
                │
        ┌───────┴────────┐
        ▼                ▼
Redis control plane   PostgreSQL checkpoints
```

Protocol code is isolated under `src/agent_platform/protocols`; the core
conversation/runtime layer does not depend on a specific frontend protocol.

## Project structure

```text
agent-protocol-platform/
├── configs/
│   ├── agents/                 # Immutable, versioned agent JSON definitions
│   └── a2a-remotes.json        # Outbound A2A allowlist
├── docs/
│   ├── architecture.md
│   ├── agent-customization.md
│   ├── deep-agent-configuration.md
│   └── protocols.md
├── examples/web/               # Minimal AG-UI + trusted A2UI renderer
├── src/agent_platform/
│   ├── api/                    # Native HTTP API
│   ├── application/            # Use cases, agent factory and policies
│   ├── bootstrap/              # Dependency construction and lifespan
│   ├── core/                   # Settings and domain errors
│   ├── domain/                 # Protocol-independent models
│   ├── infrastructure/redis/   # Redis implementations
│   ├── protocols/
│   │   ├── a2a/                # Server, executor, client and delegation tool
│   │   ├── ag_ui/              # Run endpoint and internal-event mapper
│   │   └── a2ui/               # Schema, catalog, service and tool
│   └── runtime/                # LangGraph worker and stream normalization
└── tests/unit/
```

## Start with Docker

```bash
cp .env.example .env
# Replace OPENAI_API_KEY and ADMIN_API_KEY.
docker compose up --build
```

The API is available at `http://localhost:8000`; OpenAPI documentation is at
`http://localhost:8000/docs`.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env
uvicorn agent_platform.main:app --reload
```

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn agent_platform.main:app --reload
```

## Custom agent

Create an immutable JSON definition, for example
`configs/agents/warehouse-v1.json`:

```json
{
  "agent_id": "warehouse",
  "version": 1,
  "name": "Warehouse Agent",
  "description": "Warehouse operations specialist",
  "system_prompt": "You are a warehouse operations agent...",
  "model": {
    "model_name": "qwen3:8b",
    "base_url": "http://host.docker.internal:11434/v1",
    "api_key_secret": "OLLAMA_API_KEY",
    "timeout_seconds": 180,
    "max_retries": 1,
    "temperature": 0.1
  },
  "tool_names": ["emit_a2ui"],
  "subagents": [
    {
      "name": "simulation-reviewer",
      "description": "Reviews simulation bottlenecks and deadlocks",
      "system_prompt": "Review routing, resource contention and throughput.",
      "tool_names": []
    }
  ],
  "enabled": true,
  "tags": ["warehouse", "ollama"]
}
```

API keys are resolved by environment-variable name; secrets are not stored in
JSON. Tools must already exist in the server-side allowlist. Arbitrary Python
or JavaScript supplied by a client is never loaded as a tool.

Reload definitions without restarting the API:

```bash
curl -X POST http://localhost:8000/api/v1/agents/reload \
  -H "X-Admin-Key: $ADMIN_API_KEY"
```

Each external thread keeps its original agent binding, even while idle. Create
a new thread ID to adopt a newly published agent version.

See `docs/agent-customization.md` and `docs/deep-agent-configuration.md` for
the complete schema and extension points.

## Main endpoints

### Native conversation API

- `POST /api/v1/threads/{thread_id}/messages`
- `GET /api/v1/threads/{thread_id}/events`
- `GET /api/v1/threads/{thread_id}/status`
- `POST /api/v1/threads/{thread_id}/cancel`

### Agent control plane

- `GET /api/v1/agents`
- `GET /api/v1/agents/definitions/{agent_id}?version=1`
- `GET /api/v1/agents/capabilities`
- `GET /api/v1/agents/schema`
- `POST /api/v1/agents/reload`
- `GET /api/v1/agents/a2a/remotes`

### AG-UI

- `POST /api/ag-ui`

`forwardedProps` accepts `mode`, `agentId`, `agentVersion`, `targetRunId`, and
optional `a2uiAction`/`a2uiDataModel` metadata.

### A2A

- Agent Card: `GET /a2a/.well-known/agent-card.json`
- JSON-RPC: `POST /a2a/`

### A2UI

- `GET /api/v1/a2ui/catalogs`
- `GET /api/v1/a2ui/catalogs/{catalog_id}`
- `POST /api/v1/threads/{thread_id}/a2ui`
- `POST /api/v1/threads/{thread_id}/a2ui/actions`

The sample web client in `examples/web/index.html` carries A2UI envelopes over
AG-UI `CUSTOM` events and returns A2UI actions through a new AG-UI run.

## Validation

Run:

```bash
python -m compileall -q src
pytest -q
ruff check src tests
```

Validation performed while building this artifact:

- Python compile check: passed.
- Tests in the build environment: `18 passed`.
- Framework/SDK-dependent tests: `4 skipped`; the build environment had an
  incomplete Deep Agents installation, so worker integration was not claimed.
- JSON configuration parsing: passed.
- Maximum configured Ruff line length: no violations detected by a local line
  scan; run the pinned Ruff package after installation for the full lint rules.

A complete end-to-end run still requires the pinned dependencies, Redis,
PostgreSQL, and a reachable model endpoint.

## Production hardening still required

- Authentication and tenant authorization on all conversation/protocol routes.
- Durable A2A task store instead of `InMemoryTaskStore`.
- TLS, remote-agent identity validation and outbound network policy.
- Redis/PostgreSQL backup, retention and observability.
- Idempotency and compensating actions for tools with external side effects.
- Rate limits, quotas, prompt/tool audit and PII/secret filtering.

## Reasoning-capable model adapters

Agent definitions support `model.adapter`:

- `openai_compatible`: `ChatOpenAI` with standardized LangChain content blocks;
- `ollama_native`: native `/api/chat` payloads with `think` and separate reasoning events;
- `registry_name`: a server-registered native `BaseChatModel` for other providers.

See `docs/model-providers-and-durability.md`.

## Persistent A2A task state

The production default is:

```env
A2A_TASK_STORE_BACKEND=postgres
A2A_TASK_TABLE_NAME=a2a_tasks
A2A_TASK_CREATE_TABLE=true
```

`memory` is retained only for explicit local tests. It should not be used when
A2A task history and status must survive process restarts.
