# Protocol endpoints

## A2A

Mounted at `/a2a`.

- Agent Card: `/a2a/.well-known/agent-card.json`
- JSON-RPC service: `/a2a/`
- Output modes: `text/plain`, `application/a2ui+json`

The A2A executor converts a protocol task into a platform conversation message,
waits for the matching internal run, and returns text/A2UI artifacts. Outbound
delegation uses an allowlisted remote-agent registry; arbitrary URLs are not
accepted by the tool, which reduces SSRF risk.

The sample uses the A2A SDK `InMemoryTaskStore`. Replace it with a durable task
store before multi-instance production deployment.

## AG-UI

`POST /api/ag-ui`

The request body is the official `RunAgentInput`. Optional platform properties
can be passed through `forwardedProps`:

```json
{
  "mode": "merge_current",
  "agentId": "default",
  "agentVersion": 1,
  "targetRunId": "optional-internal-run-id"
}
```

The response is an SSE stream containing standard AG-UI events:

- `RUN_STARTED`
- `TEXT_MESSAGE_START`
- `TEXT_MESSAGE_CONTENT`
- `TEXT_MESSAGE_END`
- `RUN_FINISHED`
- `RUN_ERROR`
- `CUSTOM` for platform lifecycle, LangGraph updates and A2UI envelopes.

A2UI is transported as `CUSTOM` with `name="a2ui"`; the value is one validated
A2UI envelope.

## A2UI

A2UI messages use the current production `v0.9.1` envelope and exactly one
server-to-client operation per message:

- `createSurface`
- `updateComponents`
- `updateDataModel`
- `deleteSurface`

The server stores the catalog binding of each surface in Redis. It rejects:

- updates before `createSurface`;
- duplicate surface creation;
- components that are absent from the trusted server-side catalog.

Endpoints:

- Catalog list: `GET /api/v1/a2ui/catalogs`
- Catalog definition: `GET /api/v1/a2ui/catalogs/{catalog_id}`
- Manual publication: `POST /api/v1/threads/{thread_id}/a2ui`
- Client action return channel: `POST /api/v1/threads/{thread_id}/a2ui/actions`

The `emit_a2ui` LangChain tool provides server-to-client publication to a
configured agent. A renderer must map component names to trusted local
components and must never execute arbitrary code from an A2UI payload.
