from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from agent_platform.application.conversation.submission import submit_idempotent
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.domain.models import (
    AgentRef,
    CancelResponse,
    MessageRequest,
    MessageResponse,
    QueueActionRequest,
    ThreadCreateRequest,
    ThreadResponse,
)
from agent_platform.security.dependencies import require_permission
from agent_platform.security.models import Permission, Principal

router = APIRouter(prefix="/api/v1", tags=["Conversations"])


@router.post(
    "/threads/{thread_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_message(
    thread_id: str,
    payload: MessageRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> MessageResponse:
    container: ApplicationContainer = request.app.state.container
    if await container.thread_access.get(thread_id) is None:
        # Transitional compatibility for clients that generated IDs locally.
        # New clients should use POST /threads.
        definition = await container.agent_provider.get(
            payload.agent_id or container.settings.default_agent_id,
            payload.agent_version,
        )
        await container.thread_access.create(
            principal=principal,
            agent_id=definition.definition.agent_id,
            agent_version=definition.definition.version,
            thread_id=thread_id,
        )
    await container.thread_access.require_write(thread_id, principal)
    return await submit_idempotent(
        thread_id=thread_id,
        request=payload,
        coordinator=container.coordinator,
        message_store=container.message_store,
        event_store=container.event_store,
    )


@router.post("/threads", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def create_thread(
    payload: ThreadCreateRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> ThreadResponse:
    container: ApplicationContainer = request.app.state.container
    definition = await container.agent_provider.get(
        payload.agent_id or container.settings.default_agent_id,
        payload.agent_version,
    )
    record = await container.thread_access.create(
        principal=principal,
        agent_id=definition.definition.agent_id,
        agent_version=definition.definition.version,
    )
    return ThreadResponse(
        thread_id=record.id,
        owner_user_id=record.owner_user_id,
        tenant_id=record.tenant_id,
        agent=AgentRef(agent_id=record.agent_id, version=record.agent_version),
        status=record.status,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


@router.post(
    "/threads/{thread_id}/cancel",
    response_model=CancelResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def cancel_thread(
    thread_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> CancelResponse:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_write(thread_id, principal)
    return await container.coordinator.cancel(thread_id=thread_id)


@router.post("/threads/{thread_id}/queue/actions")
async def queue_action(
    thread_id: str,
    payload: QueueActionRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_write(thread_id, principal)
    return await container.coordinator.queue_action(thread_id=thread_id, action=payload.action)


@router.get("/threads/{thread_id}/status")
async def thread_status(
    thread_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_read(thread_id, principal)
    return await container.coordinator.get_status(thread_id=thread_id)


@router.get("/threads")
async def list_threads(
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> list[dict[str, str]]:
    container: ApplicationContainer = request.app.state.container
    records = await container.thread_access.list_for(principal)
    return [
        {
            "thread_id": record.id,
            "latest_event_id": await container.event_store.latest_id(record.id),
            "updated_at": record.updated_at.isoformat(),
        }
        for record in records
    ]


@router.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> None:
    """Delete a thread's history, checkpoint, queued state, and A2UI surfaces."""
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_write(thread_id, principal)
    current = await container.coordinator.get_status(thread_id=thread_id)
    if current.get("active_run") is not None or int(current.get("queued_messages", 0)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a running thread; cancel it and try again.",
        )

    binding = current.get("agent_binding")
    if isinstance(binding, dict):
        checkpoint = container.checkpointer_registry.resolve("postgres")
        if checkpoint is not None:
            checkpoint_thread_id = f"{binding['agent_id']}:v{binding['version']}:{thread_id}"
            await checkpoint.adelete_thread(checkpoint_thread_id)
    await container.a2ui_service.delete_thread(thread_id)
    await container.repository.delete_thread(thread_id)
    await container.event_store.delete_thread(thread_id)
    await container.thread_access.mark_deleted(thread_id, principal)


@router.get("/threads/{thread_id}/history")
async def thread_history(
    thread_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> list[dict[str, object]]:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_read(thread_id, principal)
    return [
        {"event_id": event_id, **event.model_dump(mode="json")}
        for event_id, event in await container.event_store.history(thread_id)
    ]


@router.get("/threads/{thread_id}/events")
async def stream_events(
    thread_id: str,
    request: Request,
    principal: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
    last_event_id: str | None = Query(default=None),
    replay: bool = Query(default=False),
) -> StreamingResponse:
    container: ApplicationContainer = request.app.state.container
    await container.thread_access.require_read(thread_id, principal)
    cursor = last_event_id or request.headers.get("Last-Event-ID") or ("0-0" if replay else "$")

    async def generator() -> AsyncIterator[str]:
        async for event_id, fields in container.event_store.stream(
            thread_id=thread_id, last_event_id=cursor
        ):
            if await request.is_disconnected():
                return
            if not event_id:
                yield ": heartbeat\n\n"
                continue
            event = container.event_store.decode(fields)
            payload = {
                "event_id": event_id,
                **event.model_dump(mode="json"),
            }
            yield (
                f"id: {event_id}\n"
                f"event: {event.event_type}\n"
                f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            )

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
