# Review of the supplied custom chat model

## What was retained

The supplied `BaseChatModel` implementation correctly identified the important
provider fields:

- Ollama-native endpoint `/api/chat`;
- request flag `think`;
- streamed `message.thinking`, `reasoning`, and `reasoning_content`;
- answer text in `message.content`;
- `bind_tools` conversion through LangChain's OpenAI-tool schema.

The rebuilt project preserves those ideas in `ChatOllamaNativeReasoning` and
normalizes them into platform events.

## Changes made

- Reasoning chunks use empty user-visible content plus
  `additional_kwargs.reasoning_content`, preventing them from being appended to
  the final answer.
- Answer, reasoning, and tool-call chunks use separate channels.
- Streaming tool calls use LangChain `tool_call_chunks` instead of treating a
  partial tool call as an already-complete tool call.
- Tool-call arguments are serialized consistently.
- Runtime kwargs cannot override the configured model, messages, or stream mode.
- Error messages include a bounded request preview without logging credentials.
- Connect retries are bounded; partially streamed responses are not replayed.
- Prior reasoning blocks are not sent back to the provider as assistant text.
- Model configuration is versioned and manageable from the Admin Console.

## Why it is not universal

The adapter is intentionally named `ollama_native` because the following are not
portable standards:

- `/api/chat`;
- `think`;
- `message.thinking`;
- Ollama tool-call response shape;
- newline-delimited JSON framing.

Other providers should use their native LangChain model integration and be
registered in `ModelRegistry`. The runtime then reads LangChain standard content
blocks and emits the same `reasoning_chunk` event where the provider exposes
reasoning or a reasoning summary.

## Known boundaries

- The custom adapter is text-first and flattens unsupported multimodal inputs.
- Some providers expose only reasoning-token counts or summaries.
- Some providers intentionally do not expose raw reasoning.
- Provider-compatible gateways often implement only a subset of the advertised
  OpenAI or Ollama schema; tool calling and stream frames require integration
  tests against the actual endpoint.
- Retrying a request after external side effects can duplicate work. Tools must
  use idempotency keys and durable operation records.
