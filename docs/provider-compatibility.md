# Provider compatibility matrix

| Provider adapter | Streaming | Tool calls | Reasoning chunks | Usage | Staging test |
| --- | --- | --- | --- | --- | --- |
| OpenAI-compatible | Supported | Supported | Adapter-dependent | Supported | Required |
| Anthropic | Adapter-dependent | Supported | Adapter-dependent | Supported | Required |
| Google | Adapter-dependent | Supported | Adapter-dependent | Supported | Required |
| Ollama/custom OpenAI-compatible | Adapter-dependent | Adapter-dependent | Usually unavailable | Adapter-dependent | Required per model |

Every enabled production model must have a paid staging smoke test that records the concrete model version and validates stream completion, a tool call, usage normalization and the expected reasoning behavior.
