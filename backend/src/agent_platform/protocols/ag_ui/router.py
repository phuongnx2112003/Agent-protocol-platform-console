from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from ag_ui.core import EventType, RunAgentInput, RunStartedEvent
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from agent_platform.application.conversation.submission import submit_idempotent
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.domain.models import MessageMode, MessageRequest
from agent_platform.protocols.a2ui.models import A2UIActionEnvelope
from agent_platform.protocols.ag_ui.mapper import AGUIRunMapper
from agent_platform.security.dependencies import require_permission
from agent_platform.security.models import Permission, Principal

router = APIRouter(tags=["AG-UI"])


@router.post("/api/ag-ui")
async def run_ag_ui(
    payload: RunAgentInput,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> StreamingResponse:
    container: ApplicationContainer = request.app.state.container
    props = _to_dict(payload.forwarded_props)
    if await container.thread_access.get(payload.thread_id) is None:
        definition = await container.agent_provider.get(
            props.get("agentId") or container.settings.default_agent_id,
            props.get("agentVersion"),
        )
        await container.thread_access.create(
            principal=principal,
            agent_id=definition.definition.agent_id,
            agent_version=definition.definition.version,
            thread_id=payload.thread_id,
        )
    await container.thread_access.require_write(payload.thread_id, principal)
    message = await _resolve_user_input(
        payload=payload,
        props=props,
        container=container,
    )
    if not message:
        raise HTTPException(status_code=422, detail="AG-UI input has no user text or A2UI action")

    try:
        default_mode = "merge_current" if props.get("a2uiAction") else "auto"
        mode = MessageMode(props.get("messageMode") or props.get("mode") or default_mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid AG-UI message mode") from exc

    client_message_id = payload.run_id
    cursor = await container.event_store.latest_id(payload.thread_id)
    await submit_idempotent(
        thread_id=payload.thread_id,
        request=MessageRequest(
            content=message,
            mode=mode,
            agent_id=props.get("agentId"),
            agent_version=props.get("agentVersion"),
            target_run_id=props.get("targetRunId"),
            client_message_id=client_message_id,
        ),
        coordinator=container.coordinator,
        message_store=container.message_store,
        event_store=container.event_store,
    )

    async def generator() -> AsyncIterator[str]:
        encoder = EventEncoder()
        yield encoder.encode(
            RunStartedEvent(
                type=EventType.RUN_STARTED,
                thread_id=payload.thread_id,
                run_id=payload.run_id,
                parent_run_id=payload.parent_run_id,
                input=payload,
            )
        )
        mapper = AGUIRunMapper(
            agui_thread_id=payload.thread_id,
            agui_run_id=payload.run_id,
            client_message_id=client_message_id,
        )
        async for _, fields in container.event_store.stream(
            thread_id=payload.thread_id,
            last_event_id=cursor,
        ):
            if await request.is_disconnected():
                return
            if not fields:
                yield ": heartbeat\n\n"
                continue
            internal_event = container.event_store.decode(fields)
            events, finished = mapper.map(internal_event)
            for event in events:
                yield encoder.encode(event)
            if finished:
                return

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _resolve_user_input(
    *,
    payload: RunAgentInput,
    props: dict[str, Any],
    container: ApplicationContainer,
) -> str:
    raw_action = props.get("a2uiAction")
    if raw_action is None:
        return _latest_user_text(payload)

    try:
        envelope = A2UIActionEnvelope.model_validate(raw_action)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid A2UI action: {exc}") from exc

    action = envelope.action
    try:
        catalog_id = await container.a2ui_service.validate_action_surface(
            thread_id=payload.thread_id,
            surface_id=action.surfaceId,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return json.dumps(
        {
            "type": "a2ui_action",
            "version": envelope.version,
            "catalogId": catalog_id,
            "action": action.model_dump(mode="json"),
            "dataModel": props.get("a2uiDataModel"),
        },
        ensure_ascii=False,
    )


def _latest_user_text(payload: RunAgentInput) -> str:
    for message in reversed(payload.messages):
        role = str(getattr(message, "role", "")).casefold()
        if "user" not in role:
            continue
        text = _extract_text(getattr(message, "content", None))
        if text:
            return text
    return ""


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        values: list[str] = []
        for item in content:
            text = getattr(item, "text", None)
            if isinstance(text, str):
                values.append(text)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                values.append(item["text"])
        return "\n".join(values).strip()
    return ""


def _to_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        result = value.model_dump(mode="json")
        return result if isinstance(result, dict) else {}
    return {}
