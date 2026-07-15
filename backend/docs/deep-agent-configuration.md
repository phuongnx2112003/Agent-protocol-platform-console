# Full Deep Agent configuration

Agent definitions are immutable JSON documents. They describe configuration;
they never contain executable Python. At startup or protected reload, the
platform validates each enabled definition, resolves allowlisted components,
and compiles one Deep Agent graph per `(agent_id, version)`.

Reference example:

```text
configs/agents/full-featured-v1.json
```

The example is disabled because it references the disabled example MCP server.
Copy it, select real allowlisted components, increment the version, and set
`enabled` to `true`.

## Mapping to `create_deep_agent`

| Deep Agents parameter | JSON/platform field | Resolution |
|---|---|---|
| `model` | `model` | Builds `ChatOpenAI` for an OpenAI-compatible endpoint or resolves a registered `BaseChatModel`. |
| `tools` | `tool_names` + `mcp` | Resolves native allowlisted tools and MCP tools. |
| `system_prompt` | `system_prompt` | Passed directly as the main system prompt. |
| `middleware` | `middleware[]` | Resolves registered middleware factories and validated config. |
| `subagents` | `subagents[]` + `registered_subagent_names` | Builds inline subagents and resolves compiled/async registered subagents. |
| `skills` | `skills[]` | Backend-relative POSIX paths to skill source directories. |
| `memory` | `memory[]` | Backend-relative paths to `AGENTS.md` memory files. |
| `permissions` | `permissions[]` | Builds ordered `FilesystemPermission` rules. |
| `backend` | `backend` | Builds state, filesystem, local shell, store, composite, or registered backend. |
| `interrupt_on` | `interrupt_on` | Maps tool names to boolean or approval configuration. |
| `response_format` | `response_format` | Uses a registered Pydantic type or an inline JSON schema. |
| `state_schema` | `state_schema_name` | Resolves an allowlisted `DeepAgentState` subclass. |
| `context_schema` | `context_schema_name` | Resolves the typed runtime-context schema. |
| `checkpointer` | `checkpointer_name` | Resolves a registered checkpointer; PostgreSQL is the default. |
| `store` | `store_name` | Resolves a registered LangGraph store. |
| `debug` | `debug` | Enables graph debugging for that agent version. |
| `name` | `graph_name` | Sets the compiled graph name. |
| `cache` | `cache_name` | Resolves a registered LangGraph cache. |

## Model selection

OpenAI-compatible configuration:

```json
{
  "model": {
    "model_name": "qwen3:8b",
    "base_url": "http://localhost:11434/v1",
    "api_key_secret": "OLLAMA_API_KEY"
  }
}
```

For Gemini, Anthropic, Bedrock, Azure-specific clients, or an internal model
wrapper, register a `BaseChatModel` in `ModelRegistry` and reference it:

```json
{
  "model": {
    "registry_name": "enterprise-bedrock"
  }
}
```

## Native tools and MCP tools

Native tools are server-owned Python functions registered in `ToolRegistry`:

```python
registry.register("emit_a2ui", create_emit_a2ui_tool(service))
```

An agent references only the allowlisted name:

```json
{
  "tool_names": ["emit_a2ui"]
}
```

MCP servers are configured centrally in `configs/mcp-servers.json`. Agent JSON
selects servers and optionally filters exposed tools:

```json
{
  "mcp": {
    "server_names": ["internal-tools"],
    "tool_allowlist": ["search_documents"],
    "tool_denylist": [],
    "handle_tool_errors": true
  }
}
```

The platform resolves server credentials from environment variables, creates a
`MultiServerMCPClient`, loads the tools, applies the allow/deny filters, and
checks for duplicate tool names across native and MCP tools.

Do not accept arbitrary MCP URLs from public chat requests. Add servers through
an authenticated administrative workflow and an outbound network allowlist.

## Middleware

Registered middleware can be configured independently for the main agent and
for each inline subagent:

```json
{
  "middleware": [
    {
      "name": "tool_audit",
      "config": {
        "include_args": false,
        "include_result": false
      }
    },
    {
      "name": "tool_retry",
      "config": {
        "max_retries": 2,
        "on_failure": "continue",
        "initial_delay": 0.5,
        "max_delay": 5.0
      }
    },
    {
      "name": "model_call_limit",
      "config": {
        "run_limit": 20,
        "exit_behavior": "error"
      }
    },
    {
      "name": "tool_call_limit",
      "config": {
        "run_limit": 30,
        "exit_behavior": "error"
      }
    }
  ]
}
```

Built-in registrations in this project:

- `tool_audit`
- `tool_retry`
- `model_call_limit`
- `tool_call_limit`

Add a custom middleware by implementing a server-side factory and registering
it in `bootstrap/lifespan.py`. JSON cannot import a Python module.

## Inline and registered subagents

Use `subagents[]` for versioned inline definitions:

```json
{
  "subagents": [
    {
      "name": "reviewer",
      "description": "Reviews technical output",
      "system_prompt": "Review the result and report defects.",
      "tool_names": [],
      "mcp": {"server_names": []},
      "middleware": [],
      "skills": ["/resources/skills/engineering/"],
      "permissions": [
        {
          "operations": ["write"],
          "paths": ["/**"],
          "mode": "deny"
        }
      ],
      "response_format": {
        "registry_name": "technical_answer"
      }
    }
  ]
}
```

Use `registered_subagent_names` when Python code registers a compiled or async
subagent that cannot be represented safely as JSON:

```json
{
  "registered_subagent_names": ["read_only_reviewer"]
}
```

## Skills and memory

Paths are POSIX paths relative to the selected backend root:

```json
{
  "skills": ["/resources/skills/"],
  "memory": ["/resources/memory/AGENTS.md"]
}
```

The startup validator checks that local filesystem resources remain under
`AGENT_ASSETS_ROOT` and exist. If `StateBackend` is used, seed required files
through `seed_files` or provide them in invocation state. If
`FilesystemBackend` is used, files are read from its `root_dir`.

`memory` here means static Deep Agents memory files loaded into the prompt. It
is distinct from LangGraph checkpoints and from the long-term semantic store.

## Permissions and interrupts

Permission rules are ordered; the first match wins:

```json
{
  "permissions": [
    {
      "operations": ["read"],
      "paths": ["/resources/**"],
      "mode": "allow"
    },
    {
      "operations": ["write"],
      "paths": ["/workspace/**"],
      "mode": "interrupt"
    },
    {
      "operations": ["read", "write"],
      "paths": ["/**"],
      "mode": "deny"
    }
  ]
}
```

Tool-specific approval:

```json
{
  "interrupt_on": {
    "delegate_to_remote_agent": {
      "allowed_decisions": ["approve", "reject"],
      "description": "Remote delegation can transmit task data."
    }
  }
}
```

Filesystem permissions apply to Deep Agents filesystem operations. They do not
automatically secure arbitrary native or MCP tools. Every side-effecting tool
must enforce its own authorization, tenant isolation, idempotency, and audit.

## Backends

Supported JSON backend kinds:

- `state`: files live in graph state/checkpoints.
- `filesystem`: files map to a configured local root.
- `local_shell`: filesystem plus shell execution; use only in an isolated
  sandbox.
- `store`: persistent file-like data in a LangGraph store namespace.
- `composite`: routes path prefixes to different backends.
- `registry`: resolves a server-registered custom backend.

Composite example:

```json
{
  "backend": {
    "kind": "composite",
    "default": {"kind": "state"},
    "routes": {
      "/resources/": {
        "kind": "filesystem",
        "root_dir": ".",
        "virtual_mode": true
      },
      "/long-term/": {
        "kind": "store",
        "namespace": ["agent-files"],
        "namespace_context_keys": ["tenant_id", "user_id"]
      }
    }
  },
  "store_name": "memory"
}
```

`LocalShellBackend` is intentionally not present in an enabled example. Never
expose it against the host filesystem in a public service.

## State schema and context schema

`state_schema_name` selects a durable state model. The example
`PlatformAgentState` extends `DeepAgentState` with:

```python
workflow_id: str
custom_data: dict[str, Any]
```

Only add serializable fields. Removing or changing existing fields can break
old checkpoints, so publish a new agent version and maintain migration rules.

`context_schema_name` validates immutable per-run context such as:

```json
{
  "context": {
    "user_id": "user-123",
    "tenant_id": "tenant-01",
    "locale": "vi-VN",
    "metadata": {}
  }
}
```

Context is not checkpointed as mutable graph state. Use it for dependencies,
tenant identity, and namespace selection.

## Checkpointer, store, and cache

The project registers:

```text
checkpointer: postgres
store:        memory
cache:        memory
```

The PostgreSQL checkpointer is durable and shared. The provided in-memory store
and cache are process-local examples. Replace them with shared production
implementations before running multiple workers when cross-worker consistency
is required.

## Structured response

Use a registered Pydantic model:

```json
{
  "response_format": {
    "registry_name": "technical_answer"
  }
}
```

Or an inline JSON schema:

```json
{
  "response_format": {
    "json_schema": {
      "type": "object",
      "properties": {
        "summary": {"type": "string"}
      },
      "required": ["summary"],
      "additionalProperties": false
    }
  }
}
```

The structured value is produced in the graph's structured-response state;
streamed natural-language chunks remain separate events.

## Capability discovery and reload

List allowlisted components:

```bash
curl http://localhost:8000/api/v1/agents/capabilities
```

Reload immutable definitions:

```bash
curl -X POST http://localhost:8000/api/v1/agents/reload \
  -H "X-Admin-Key: $ADMIN_API_KEY"
```

Reload validates the complete candidate set before replacing the current
registry. Existing runs keep their compiled graph and version.
