from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.types import interrupt

from agent_platform.protocols.a2ui.models import A2UIMessage
from agent_platform.protocols.a2ui.service import A2UIService


def _legacy_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(filter(None, (_legacy_text(item) for item in value)))
    if isinstance(value, dict):
        label = value.get("label")
        item_value = value.get("value")
        if label is not None or item_value is not None:
            return ": ".join(str(item) for item in (label, item_value) if item is not None)
        return "\n".join(filter(None, (_legacy_text(item) for item in value.values())))
    return str(value) if value is not None else ""


def _normalize_operation_envelopes(raw: list[Any]) -> list[Any]:
    """Accept the common LLM ``operation`` envelope before schema validation.

    A2UI v0.9.1 names the operation as a top-level key.  Some tool-capable
    models instead produce ``{"operation": "updateComponents", ...}``.
    This conversion is deliberately limited to the four known declarative
    operations; all other values remain invalid and are rejected normally.
    """
    operations = {
        "createSurface",
        "updateComponents",
        "updateDataModel",
        "deleteSurface",
    }
    normalized: list[Any] = []
    for item in raw:
        if not isinstance(item, dict):
            normalized.append(item)
            continue

        operation = item.get("operation")
        if operation not in operations or operation in item:
            normalized.append(item)
            continue

        payload = {key: value for key, value in item.items() if key not in {"operation", "version"}}
        normalized.append({
            "version": item.get("version", "v0.9.1"),
            str(operation): payload,
        })
    return normalized


def _normalize_legacy_messages(raw: list[Any]) -> list[dict[str, Any]] | None:
    """Convert the simple legacy render shape into safe basic-v1 components."""
    if not raw or not all(isinstance(item, dict) for item in raw):
        return None
    if not all(item.get("operation") == "render" or "component" in item for item in raw):
        return None

    surface_id = f"generated-{uuid4().hex[:10]}"
    components: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        props = item.get("props") if isinstance(item.get("props"), dict) else {}
        title = str(props.get("title") or "Generated UI")
        body = _legacy_text(props.get("content") or props.get("items") or props)
        card_id = f"card-{index}"
        text_id = f"text-{index}"
        components.append(
            {
                "id": card_id,
                "component": "Card",
                "title": title,
                "children": [text_id],
            }
        )
        components.append(
            {
                "id": text_id,
                "component": "Text",
                "text": body or title,
            }
        )

    return [
        {
            "version": "v0.9.1",
            "createSurface": {"surfaceId": surface_id, "catalogId": "basic-v1"},
        },
        {
            "version": "v0.9.1",
            "updateComponents": {
                "surfaceId": surface_id,
                "components": components,
            },
        },
    ]


def create_emit_a2ui_tool(service: A2UIService):
    @tool
    async def emit_a2ui(messages_json: str, config: RunnableConfig) -> str:
        """Emit a validated A2UI declarative interface to the current frontend.

        `messages_json` must be a JSON array. To render UI, send BOTH operations:
        1. {"version":"v0.9.1","createSurface":{"surfaceId":"result","catalogId":"basic-v1"}}
        2. Then updateComponents for the same surfaceId, containing a Card root
        with a Text child. Each component needs a unique `id` and `component`.
        Supported component names are Column, Stack, Row, Grid, Card, Heading,
        Text, Divider, Spacer, Badge, Alert, Input, Textarea, Select, Checkbox,
        Button, Link, Image, Progress, Spinner, List, Table and EmptyState. For
        a real form field use, for example,
        {"id":"product","component":"Input","label":"Tên sản phẩm",
        "path":"/product","placeholder":"Nhập tên sản phẩm"}. Input values are
        stored in the surface data model and submitted with Button actions.
        Put properties directly on each component and make `children` an array of
        component IDs. A nested `props.children` tree is accepted and normalized.
        Do not use an `operation` field: `updateComponents` itself must be the
        top-level key, e.g. {"version":"v0.9.1","updateComponents":
        {"surfaceId":"result","components":[...]}}.
        When clarification is required, render choices instead of asking a plain-text
        question: use Select for one choice, Checkbox components for multiple choices,
        Input/Textarea for free text, and a Button action such as `submit_clarification`.
        The submitted dataModel is routed back to the agent as the user's next turn.
        Never use `operation: render`, lowercase component names, or top-level
        `component`/`props`. Never emit JavaScript, HTML, credentials, or code.
        """

        try:
            raw = json.loads(messages_json)
        except json.JSONDecodeError as exc:
            return f"A2UI rejected: invalid JSON ({exc.msg})"
        if not isinstance(raw, list):
            return "A2UI rejected: the root value must be a JSON array"

        original_raw = raw
        raw = _normalize_operation_envelopes(raw)
        normalized_payload = raw != original_raw
        try:
            messages = [A2UIMessage.model_validate(item) for item in raw]
        except Exception:
            normalized = _normalize_legacy_messages(raw)
            if normalized is None:
                return (
                    "A2UI rejected: invalid v0.9.1 operations. Retry with a JSON array "
                    "containing createSurface(catalogId='basic-v1') followed by "
                    "updateComponents. Do not use operation='render' or component/props "
                    "at the top level."
                )
            messages = [A2UIMessage.model_validate(item) for item in normalized]
            normalized_payload = True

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
        suffix = " Non-canonical A2UI payload was normalized." if normalized_payload else ""
        return f"Published {len(event_ids)} A2UI message(s).{suffix}"

    return emit_a2ui


def create_request_user_input_tool(service: A2UIService):
    @tool
    async def request_user_input(messages_json: str, config: RunnableConfig) -> str:
        """Render an A2UI form and pause this agent until the user submits it.

        Use this when a required decision is genuinely missing. The JSON uses the
        same A2UI v0.9.1 operations as ``emit_a2ui`` and must include a Button
        action (for example ``submit_clarification``). The tool creates the UI,
        checkpoints the graph with a real LangGraph interrupt, and returns the
        submitted data model when the user resumes the run.
        """
        try:
            raw = json.loads(messages_json)
        except json.JSONDecodeError as exc:
            return f"A2UI clarification rejected: invalid JSON ({exc.msg})"
        if not isinstance(raw, list):
            return "A2UI clarification rejected: the root value must be a JSON array"

        original_raw = raw
        raw = _normalize_operation_envelopes(raw)
        normalized_payload = raw != original_raw
        try:
            messages = [A2UIMessage.model_validate(item) for item in raw]
        except Exception:
            normalized = _normalize_legacy_messages(raw)
            if normalized is None:
                return "A2UI clarification rejected: invalid v0.9.1 operations"
            messages = [A2UIMessage.model_validate(item) for item in normalized]
            normalized_payload = True

        metadata: dict[str, Any] = dict(config.get("metadata", {}))
        thread_id = metadata.get("external_thread_id")
        run_id = metadata.get("run_id")
        if not thread_id:
            return "A2UI clarification rejected: external_thread_id is missing"

        # On resume LangGraph re-executes the interrupted node from its start.
        # The createSurface operation is therefore allowed to already exist;
        # update operations are still published so the renderer remains current.
        for message in messages:
            try:
                await service.publish(
                    thread_id=str(thread_id),
                    run_id=str(run_id) if run_id else None,
                    messages=[message],
                )
            except ValueError as exc:
                if message.createSurface is None or "already exists" not in str(exc):
                    return f"A2UI clarification rejected: {exc}"

        resumed = interrupt(
            {
                "kind": "a2ui_user_input",
                "thread_id": str(thread_id),
                "run_id": str(run_id) if run_id else None,
            }
        )
        suffix = " Non-canonical A2UI payload was normalized." if normalized_payload else ""
        return f"Received user input: {json.dumps(resumed, ensure_ascii=False)}.{suffix}"

    return request_user_input
