from __future__ import annotations

from typing import Any

from agent_platform.runtime.json_utils import json_safe

_REASONING_TYPES = {"reasoning", "thinking", "analysis"}
_REASONING_KEYS = (
    "reasoning_content",
    "reasoning_delta",
    "reasoning",
    "thinking",
    "analysis",
)


def normalize_stream_item(item: Any) -> list[tuple[str, dict[str, Any]]]:
    """Normalize LangGraph stream items into provider-neutral platform events."""

    if not isinstance(item, dict):
        return [("agent_chunk", {"data": json_safe(item)})]

    item_type = item.get("type")
    namespace = json_safe(item.get("ns", ()))
    data = item.get("data")

    if item_type == "messages":
        message = data
        stream_metadata: Any = {}
        if isinstance(data, tuple) and len(data) == 2:
            message, stream_metadata = data

        events: list[tuple[str, dict[str, Any]]] = []
        reasoning = _extract_reasoning_text(message)
        if reasoning:
            events.append(
                (
                    "reasoning_chunk",
                    {
                        "content": reasoning,
                        "message_type": type(message).__name__,
                        "metadata": json_safe(stream_metadata),
                        "response_metadata": json_safe(
                            getattr(message, "response_metadata", None)
                        ),
                        "namespace": namespace,
                    },
                )
            )

        answer_content = _extract_answer_content(message)
        tool_call_chunks = json_safe(getattr(message, "tool_call_chunks", None))
        if answer_content or tool_call_chunks:
            events.append(
                (
                    "message_chunk",
                    {
                        "content": json_safe(answer_content),
                        "message_type": type(message).__name__,
                        "tool_call_chunks": tool_call_chunks,
                        "metadata": json_safe(stream_metadata),
                        "response_metadata": json_safe(
                            getattr(message, "response_metadata", None)
                        ),
                        "namespace": namespace,
                    },
                )
            )

        usage = _extract_usage(message, stream_metadata)
        if usage:
            events.append(("token_usage", usage))

        return events

    if item_type == "updates":
        return [("graph_update", {"data": json_safe(data), "namespace": namespace})]

    return [
        (
            "agent_chunk",
            {
                "stream_type": item_type,
                "data": json_safe(data),
                "namespace": namespace,
            },
        )
    ]


def _extract_usage(message: Any, stream_metadata: Any) -> dict[str, int]:
    """Normalize provider-specific usage metadata into token counts."""
    candidates: list[Any] = []
    if isinstance(stream_metadata, dict):
        candidates.extend((stream_metadata.get("usage"), stream_metadata))
    for value in (
        getattr(message, "usage_metadata", None),
        getattr(message, "response_metadata", None),
    ):
        candidates.append(value)

    aliases = {
        "input_tokens": ("input_tokens", "prompt_tokens", "prompt_eval_count"),
        "output_tokens": ("output_tokens", "completion_tokens", "eval_count"),
        "total_tokens": ("total_tokens",),
    }
    result: dict[str, int] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        for nested_key in ("usage", "token_usage"):
            nested = candidate.get(nested_key)
            if isinstance(nested, dict):
                candidates.append(nested)
        for name, keys in aliases.items():
            if name in result:
                continue
            for key in keys:
                value = candidate.get(key)
                if isinstance(value, (int, float)) and value >= 0:
                    result[name] = int(value)
                    break
    if "total_tokens" not in result and {"input_tokens", "output_tokens"}.issubset(result):
        result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    return result


def _extract_reasoning_text(message: Any) -> str:
    if message is None:
        return ""

    additional_kwargs = getattr(message, "additional_kwargs", None)
    response_metadata = getattr(message, "response_metadata", None)
    explicit_channel = None
    if isinstance(response_metadata, dict):
        explicit_channel = response_metadata.get("_custom_channel")
    if explicit_channel is None and isinstance(additional_kwargs, dict):
        explicit_channel = additional_kwargs.get("channel")

    values: list[str] = []
    values.extend(_reasoning_values_from_mapping(additional_kwargs))

    try:
        blocks = getattr(message, "content_blocks", [])
    except Exception:
        blocks = []
    values.extend(_reasoning_values_from_blocks(blocks))

    # Compatibility fallback for provider-native content arrays.
    values.extend(_reasoning_values_from_blocks(getattr(message, "content", None)))

    if explicit_channel == "reasoning" and not values:
        content = getattr(message, "content", None)
        if isinstance(content, str):
            values.append(content)

    return _join_unique(values)


def _extract_answer_content(message: Any) -> str:
    if message is None:
        return ""

    additional_kwargs = getattr(message, "additional_kwargs", None)
    response_metadata = getattr(message, "response_metadata", None)
    channel = None
    if isinstance(response_metadata, dict):
        channel = response_metadata.get("_custom_channel")
    if channel is None and isinstance(additional_kwargs, dict):
        channel = additional_kwargs.get("channel")
    if channel == "reasoning":
        return ""

    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        text = getattr(message, "text", "")
        return str(text) if isinstance(text, str) else ""

    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
            continue
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").casefold()
        if block_type in _REASONING_TYPES:
            continue
        text = block.get("text")
        if isinstance(text, str):
            parts.append(text)
    return "".join(parts)


def _reasoning_values_from_mapping(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return []
    result: list[str] = []
    for key in _REASONING_KEYS:
        candidate = value.get(key)
        if isinstance(candidate, str) and candidate:
            result.append(candidate)
    return result


def _reasoning_values_from_blocks(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for block in value:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").casefold()
        if block_type not in _REASONING_TYPES:
            continue
        for key in ("reasoning", "thinking", "analysis", "text", "summary"):
            candidate = block.get(key)
            if isinstance(candidate, str) and candidate:
                result.append(candidate)
                break
    return result


def _join_unique(values: list[str]) -> str:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return "".join(result)
