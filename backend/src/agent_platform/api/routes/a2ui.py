from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from agent_platform.application.conversation.submission import submit_idempotent
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.domain.models import AgentEvent, MessageMode, MessageRequest
from agent_platform.protocols.a2ui.models import (
    A2UIActionRequest,
    A2UIPublishRequest,
)
from agent_platform.security.dependencies import require_permission
from agent_platform.security.models import Permission, Principal

router = APIRouter(prefix="/api/v1", tags=["A2UI"])


@router.get("/a2ui/catalogs")
async def list_catalogs(
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLATFORM_READ))],
) -> dict[str, list[str]]:
    container: ApplicationContainer = request.app.state.container
    return {"catalogs": container.a2ui_catalogs.list_ids()}


@router.get("/a2ui/catalogs/{catalog_id}")
async def get_catalog(
    catalog_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLATFORM_READ))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    try:
        return container.a2ui_catalogs.get(catalog_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/threads/{thread_id}/a2ui", status_code=202)
async def publish_a2ui(
    thread_id: str,
    payload: A2UIPublishRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_write(thread_id, principal)
    try:
        event_ids = await container.a2ui_service.publish(
            thread_id=thread_id,
            run_id=payload.run_id,
            messages=payload.messages,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "accepted", "event_ids": event_ids}


@router.post("/threads/{thread_id}/a2ui/actions", status_code=202)
async def submit_a2ui_action(
    thread_id: str,
    payload: A2UIActionRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> dict[str, object]:
    """Receive a trusted renderer action and route it back to the agent.

    A2UI is transport-neutral. This native HTTP binding converts the action
    into a structured user turn. AG-UI or A2A clients can carry the same action
    through their own metadata/message channels.
    """

    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_write(thread_id, principal)
    action = payload.message.action
    try:
        catalog_id = await container.a2ui_service.validate_action_surface(
            thread_id=thread_id,
            surface_id=action.surfaceId,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    content = json.dumps(
        {
            "type": "a2ui_action",
            "version": payload.message.version,
            "catalogId": catalog_id,
            "action": action.model_dump(mode="json"),
            "dataModel": payload.data_model,
        },
        ensure_ascii=False,
    )
    # A request_user_input tool creates a durable interrupt record. The action
    # resumes that checkpoint instead of starting a second independent turn.
    resume_context: dict[str, object] = {}
    interrupt = await container.interrupt_store.pending(
        thread_id=thread_id, run_id=payload.target_run_id
    )
    if interrupt is not None:
        if not await container.interrupt_store.resolve(
            interrupt_id=interrupt.id, user_id=principal.user_id
        ):
            raise HTTPException(status_code=409, detail="A2UI interrupt has already been resolved")
        resume_context = {
            "__a2ui_resume__": payload.data_model,
            "__a2ui_surface_id__": action.surfaceId,
            "__a2ui_action_name__": action.name,
        }
    result = await submit_idempotent(
        thread_id=thread_id,
        request=MessageRequest(
            content=content,
            mode=MessageMode.MERGE_CURRENT,
            agent_id=payload.agent_id,
            agent_version=payload.agent_version,
            target_run_id=payload.target_run_id,
            context=resume_context,
        ),
        coordinator=container.coordinator,
        message_store=container.message_store,
        event_store=container.event_store,
    )
    await container.event_store.publish(
        AgentEvent(
            thread_id=thread_id,
            run_id=result.active_run_id,
            event_type="a2ui_action_received",
            payload={
                "surface_id": action.surfaceId,
                "source_component_id": action.sourceComponentId,
                "action_name": action.name,
                "client_message_id": result.client_message_id,
            },
        )
    )
    return {
        "status": "accepted",
        "message_id": result.client_message_id,
        "resolved_mode": result.resolved_mode,
        "action": result.action,
        "active_run_id": result.active_run_id,
    }
