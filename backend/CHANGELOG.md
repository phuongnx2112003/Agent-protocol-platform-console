# Changelog

## 0.4.0

- Added authenticated administration APIs for agent definitions.
- Added atomic file writes and Redis configuration revision reloads.
- Added MCP and A2A remote administration.
- Added React administration console and agent playground.


## 0.3.0

- Added full `create_deep_agent` configuration mapping.
- Added MCP server registry and dynamic MCP tool loading.
- Added configurable middleware registry with audit, retry, and call limits.
- Added skills, memory, filesystem permissions, backend routing, interrupts,
  structured responses, state/context schemas, checkpointer, store, cache, and
  debug/name configuration.
- Added registered compiled/async subagent extension point.
- Added model registry for arbitrary server-owned `BaseChatModel` instances.
- Added agent capabilities and JSON Schema endpoints.
- Added complete disabled reference definition and configuration guide.

## 0.5.0

- Added Ollama-native reasoning model adapter with separate reasoning, answer,
  and tool-call streaming channels.
- Added provider-neutral reasoning extraction from LangChain standard content
  blocks.
- Added Admin Console fields for model adapter, thinking, headers, and native
  API path.
- Replaced A2A `InMemoryTaskStore` production default with PostgreSQL
  `DatabaseTaskStore`.
- Replaced LangGraph `InMemoryStore` with `AsyncPostgresStore`.
- Added an explicit safety guard around the disposable in-memory A2A option.
- Added dedicated reasoning UI and AG-UI custom reasoning events.
