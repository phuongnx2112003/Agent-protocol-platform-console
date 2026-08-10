from __future__ import annotations

from agent_platform.application.conversation.coordinator import ConversationCoordinator
from agent_platform.application.conversation.message_store import ConversationMessageStore
from agent_platform.core.errors import ErrorCode, ResourceConflictError
from agent_platform.domain.models import AgentEvent, MessageRequest, MessageResponse
from agent_platform.infrastructure.redis.event_store import RedisEventStore


async def submit_idempotent(
    *,
    thread_id: str,
    request: MessageRequest,
    coordinator: ConversationCoordinator,
    message_store: ConversationMessageStore,
    event_store: RedisEventStore,
) -> MessageResponse:
    existing = await message_store.get(
        thread_id=thread_id, client_message_id=request.client_message_id
    )
    if existing is not None:
        previous = message_store.response_from(existing)
        if previous is not None:
            await event_store.publish(
                AgentEvent(
                    thread_id=thread_id,
                    run_id=previous.active_run_id,
                    event_type="message_duplicate",
                    payload={"client_message_id": request.client_message_id},
                )
            )
            return previous
        raise ResourceConflictError(
            "A message with this client_message_id is already being processed",
            code=ErrorCode.MESSAGE_IN_PROGRESS,
        )

    record, reserved = await message_store.reserve(thread_id=thread_id, request=request)
    previous = message_store.response_from(record)
    if previous is not None:
        return previous
    if not reserved:
        raise ResourceConflictError(
            "A message with this client_message_id is already being processed",
            code=ErrorCode.MESSAGE_IN_PROGRESS,
        )
    if not await message_store.claim_for_dispatch(record_id=record.id):
        raise ResourceConflictError(
            "A message with this client_message_id is already being dispatched",
            code=ErrorCode.MESSAGE_IN_PROGRESS,
        )
    try:
        response = await coordinator.submit(thread_id=thread_id, request=request)
    except Exception as exc:
        await message_store.mark_failed(record_id=record.id, detail=str(exc))
        await event_store.publish(
            AgentEvent(
                thread_id=thread_id,
                run_id=None,
                event_type="message_dispatch_failed",
                payload={"client_message_id": request.client_message_id, "attempt": 1},
            )
        )
        raise
    await message_store.mark_accepted(record_id=record.id, response=response)
    await event_store.publish(
        AgentEvent(
            thread_id=thread_id,
            run_id=response.active_run_id,
            event_type="message_accepted",
            payload={
                "client_message_id": request.client_message_id,
                "action": response.action,
            },
        )
    )
    return response
