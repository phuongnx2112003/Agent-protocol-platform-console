# Model providers, reasoning streams, and durability

## Provider strategy

The platform intentionally separates provider adapters instead of pretending that
one HTTP schema works for every model vendor.

### `openai_compatible`

Use this adapter for endpoints implementing the OpenAI chat/responses semantics
through `ChatOpenAI`. The model is initialized with `output_version="v1"`, which
lets LangChain normalize provider-supported text and reasoning into standard
content blocks.

Example:

```json
{
  "adapter": "openai_compatible",
  "model_name": "gpt-5-mini",
  "base_url": "https://api.openai.com/v1",
  "api_key_secret": "OPENAI_API_KEY",
  "extra": {
    "reasoning_effort": "medium"
  }
}
```

An OpenAI-compatible gateway is not guaranteed to implement every OpenAI field.
Its tool calling, reasoning, usage, multimodal, and streaming behavior must still
be verified against that gateway.

### `ollama_native`

Use this adapter for Ollama-native or compatible `/api/chat` endpoints. It sends
`think`, reads `message.thinking`, `message.reasoning`, or
`message.reasoning_content`, and emits reasoning separately from answer text.

```json
{
  "adapter": "ollama_native",
  "model_name": "nemotron-3-super:cloud",
  "base_url": "https://ollama.com",
  "api_path": "/api/chat",
  "api_key_secret": "OLLAMA_KEY",
  "api_key_header": "Authorization",
  "api_key_prefix": "Bearer ",
  "enable_thinking": true
}
```

This adapter is text-first. It does not claim universal multimodal compatibility.
For Anthropic, Gemini, Bedrock, Azure, or another provider, register that
provider's native LangChain `BaseChatModel` in `ModelRegistry`, then reference it
with `registry_name`.

## Internal streaming events

The runtime normalizes model output into three independent channels:

- `reasoning_chunk`: provider-returned reasoning or reasoning summary;
- `message_chunk`: user-visible answer text and tool-call chunks;
- `graph_update`: LangGraph node/state updates.

The frontend renders reasoning in a separate collapsible panel. AG-UI transports
reasoning as a custom event named `platform.reasoning.chunk`; normal answer text
continues to use AG-UI text-message events.

The platform only surfaces reasoning content returned by the provider. It does
not infer or reconstruct hidden chain-of-thought.

## Durable and transient state

### PostgreSQL

PostgreSQL is the durable source of truth for:

- LangGraph checkpoints and conversation execution state;
- LangGraph long-term Store entries;
- A2A task status, history, artifacts, and metadata.

A2A uses `DatabaseTaskStore` by default and stores rows in `a2a_tasks`. The
in-memory task store remains available only as an explicit local-development
option.

### Redis

Redis is the operational control plane for:

- active-run ownership and status;
- pending-turn queues;
- steering commands;
- worker heartbeats and distributed locks;
- replayable SSE/internal event streams;
- configuration revision notifications.

The supplied Compose configuration enables AOF and mounts Redis data to a named
volume. In an external deployment, Redis persistence, replication, backup, and
failover must be configured by the operator.

### Files or an external configuration store

Versioned agent definitions, MCP server definitions, A2A remote allowlists,
skills, and static memory files are persisted on the mounted filesystem. They
should be backed up or managed with Git. They are not process memory.

### Memory-only by design

The following are safe to recreate after a process restart:

- compiled-agent cache;
- LangChain model/client objects;
- `RunControl` and local asyncio tasks;
- worker-local locks and queues;
- optional response cache.

They must never be treated as the authoritative record of a conversation or A2A
task.

## Recovery boundary

Persisting an A2A task prevents its status, history, and artifacts from
vanishing when the server process dies. It does not magically continue the exact
Python coroutine that was running. LangGraph checkpoints preserve the last
committed graph boundary, so execution can be resumed or retried from a durable
checkpoint, but tool calls or external side effects that occurred after the last
checkpoint require idempotency keys or compensating actions.

For strict automatic failover, deploy a durable work queue and a recovery worker
that claims orphaned executions, validates the last checkpoint, and resumes them.
This project deliberately does not claim exactly-once execution for external
side effects.
