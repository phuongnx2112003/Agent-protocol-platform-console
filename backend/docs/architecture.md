# Architecture

## Layer boundaries

```text
Inbound adapters
├── Native REST/SSE
├── AG-UI
├── A2A server
└── A2UI actions
          │
Application
├── ConversationCoordinator
├── MessagePolicyResolver
└── AgentProvider
          │
Agent construction
├── immutable AgentDefinition repository
├── ToolRegistry allowlist
├── internal subagent definitions
└── compiled graph cache
          │
Runtime
├── WorkerRuntime
├── RunControl graceful drain
└── LangGraph checkpoint branching
          │
Infrastructure
├── Redis control plane
└── PostgreSQL checkpoint data plane
```

## Protocol responsibilities

- **A2A** handles remote discovery, task invocation, streaming status and
  artifacts. The same platform also exposes itself as an A2A server.
- **AG-UI** is the low-latency frontend event transport. Internal Redis events
  are translated to typed AG-UI lifecycle, text and custom events.
- **A2UI** is declarative UI data, not an execution transport. It is validated
  against a trusted catalog and carried over AG-UI custom events or A2A parts.

## Dynamic agent lifecycle

Definitions are immutable JSON documents under `configs/agents`. The runtime
resolves the latest enabled version, compiles it once and caches by
`(agent_id, version)`. The external thread stores a persistent Redis binding to
that version, so even later idle turns remain on the same conversation graph.

Internal subagents are created as Deep Agent dictionary-based subagents.
Remote agents remain outside the process and are invoked through A2A.

## Mid-run steering

- `merge_current`: graceful drain, fork from the drained checkpoint, append the
  new message.
- `answer_separately`: enqueue in Redis FIFO; the current run is not
  interrupted.
- `latest_only`: graceful drain, clear pending turns, fork from the pre-run
  checkpoint.

The model request currently in flight cannot receive new tokens. Steering takes
effect at the next LangGraph superstep boundary.

## State placement

| State | Store |
|---|---|
| Thread-to-agent binding | Redis string |
| Active run, owner, status | Redis hash |
| Steering commands | Redis stream |
| Pending separate turns | Redis list |
| Frontend/protocol events | Redis stream |
| Worker health and locks | Redis keys with TTL |
| LangGraph state/history | PostgreSQL checkpointer |
| A2UI surface-to-catalog binding | Redis key |
