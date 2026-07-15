from __future__ import annotations

from typing import Any

from agent_platform.runtime.json_utils import json_safe


def normalize_stream_item(item: Any) -> tuple[str, dict[str, Any]]:
    if not isinstance(item, dict):
        return "agent_chunk", {"data": json_safe(item)}

    item_type = item.get("type")
    namespace = json_safe(item.get("ns", ()))
    data = item.get("data")

    if item_type == "messages":
        message = data
        metadata: Any = {}
        if isinstance(data, tuple) and len(data) == 2:
            message, metadata = data
        return "message_chunk", {
            "content": json_safe(getattr(message, "content", None)),
            "message_type": type(message).__name__,
            "tool_call_chunks": json_safe(getattr(message, "tool_call_chunks", None)),
            "metadata": json_safe(metadata),
            "namespace": namespace,
        }

    if item_type == "updates":
        return "graph_update", {"data": json_safe(data), "namespace": namespace}

    return "agent_chunk", {
        "stream_type": item_type,
        "data": json_safe(data),
        "namespace": namespace,
    }
