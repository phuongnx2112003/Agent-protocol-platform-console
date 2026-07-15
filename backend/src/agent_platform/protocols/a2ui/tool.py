from __future__ import annotations

import json
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from agent_platform.protocols.a2ui.models import A2UIMessage
from agent_platform.protocols.a2ui.service import A2UIService


def create_emit_a2ui_tool(service: A2UIService):
    @tool
    async def emit_a2ui(messages_json: str, config: RunnableConfig) -> str:
        """Emit a validated A2UI declarative interface to the current frontend.

        `messages_json` must be a JSON array containing A2UI v0.9.1 messages.
        Use trusted catalog component names only. Never emit JavaScript, HTML,
        event handlers, URLs with credentials, or executable source code.
        """

        try:
            raw = json.loads(messages_json)
        except json.JSONDecodeError as exc:
            return f"A2UI rejected: invalid JSON ({exc.msg})"
        if not isinstance(raw, list):
            return "A2UI rejected: the root value must be a JSON array"

        try:
            messages = [A2UIMessage.model_validate(item) for item in raw]
        except Exception as exc:
            return f"A2UI rejected: {exc}"

        metadata: dict[str, Any] = dict(config.get("metadata", {}))
        thread_id = metadata.get("external_thread_id")
        run_id = metadata.get("run_id")
        if not thread_id:
            return "A2UI rejected: external_thread_id is missing from run metadata"

        event_ids = await service.publish(
            thread_id=str(thread_id),
            run_id=str(run_id) if run_id else None,
            messages=messages,
        )
        return f"Published {len(event_ids)} A2UI message(s)."

    return emit_a2ui
