from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.domain.models import CancelResponse, MessageRequest, MessageResponse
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
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> MessageResponse:
    container: ApplicationContainer = request.app.state.container
    return await container.coordinator.submit(thread_id=thread_id, request=payload)


@router.post(
    "/threads/{thread_id}/cancel",
    response_model=CancelResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def cancel_thread(
    thread_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> CancelResponse:
    container: ApplicationContainer = request.app.state.container
    return await container.coordinator.cancel(thread_id=thread_id)


@router.get("/threads/{thread_id}/status")
async def thread_status(
    thread_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    return await container.coordinator.get_status(thread_id=thread_id)


@router.get("/threads")
async def list_threads(
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> list[dict[str, str]]:
    container: ApplicationContainer = request.app.state.container
    return await container.event_store.list_threads()


@router.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> None:
    """Delete a thread's history, checkpoint, queued state, and A2UI surfaces."""
    container: ApplicationContainer = request.app.state.container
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
            checkpoint_thread_id = (
                f"{binding['agent_id']}:v{binding['version']}:{thread_id}"
            )
            await checkpoint.adelete_thread(checkpoint_thread_id)
    await container.a2ui_service.delete_thread(thread_id)
    await container.repository.delete_thread(thread_id)
    await container.event_store.delete_thread(thread_id)


@router.get("/threads/{thread_id}/history")
async def thread_history(
    thread_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
) -> list[dict[str, object]]:
    container: ApplicationContainer = request.app.state.container
    return [
        {"event_id": event_id, **event.model_dump(mode="json")}
        for event_id, event in await container.event_store.history(thread_id)
    ]


@router.get("/threads/{thread_id}/events")
async def stream_events(
    thread_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLAYGROUND_USE))],
    last_event_id: str | None = Query(default=None),
    replay: bool = Query(default=False),
) -> StreamingResponse:
    container: ApplicationContainer = request.app.state.container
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
