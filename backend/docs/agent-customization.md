# Agent customization

## Versioning model

Definitions are immutable documents keyed by `(agent_id, version)`. Publish a
change by adding a higher-version JSON file. The provider caches compiled
graphs by the same key.

A conversation thread is bound to one version. Existing executions do not
change when definitions are reloaded. Create a new thread ID when switching to
another agent identity or version.

## Supported customization

The dynamic factory exposes all relevant `create_deep_agent` inputs:

- OpenAI-compatible model and provider-specific extras.
- Native allowlisted tools and MCP tools.
- System prompt.
- Main-agent and subagent middleware.
- Inline, registered compiled, and registered async subagents.
- Skills and static memory files.
- Filesystem permissions.
- State/filesystem/shell/store/composite/custom backend.
- Tool interrupts and human approval configuration.
- Pydantic or JSON-schema response format.
- Durable state schema and immutable runtime context schema.
- Checkpointer, store, debug mode, graph name, and cache.

See `docs/deep-agent-configuration.md` and
`configs/agents/full-featured-v1.json`.

## Registry model

JSON references names only. Server-side registries resolve trusted Python
objects:

```text
ModelRegistry
ToolRegistry
MiddlewareRegistry
SubagentRegistry
ResponseFormatRegistry
StateSchemaRegistry
ContextSchemaRegistry
CheckpointerRegistry
StoreRegistry
CacheRegistry
BackendRegistry
MCPServerRegistry
```

This avoids arbitrary module import and remote code execution through agent
configuration.

## Native tools versus MCP

Native tools run in this service and are registered explicitly. MCP tools are
loaded from centrally configured MCP servers. Public requests cannot supply an
MCP URL. Apply outbound allowlists, authentication, timeouts, and tool-level
authorization.

## Internal subagents versus A2A

Use inline or registered Deep Agent subagents when the work belongs in the same
runtime and trust boundary. Use A2A delegation when another independently
deployed agent owns the capability.

## Hot reload

```bash
curl -X POST http://localhost:8000/api/v1/agents/reload \
  -H "X-Admin-Key: $ADMIN_API_KEY"
```

The repository parses and validates a complete candidate map before replacing
the active definitions. The compiled-agent cache is closed and invalidated for
future resolutions. Existing runs retain their resolved graph.
