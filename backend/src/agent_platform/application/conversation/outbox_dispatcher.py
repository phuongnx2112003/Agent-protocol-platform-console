from __future__ import annotations

import asyncio
import logging

from agent_platform.application.conversation.coordinator import ConversationCoordinator
from agent_platform.application.conversation.message_store import ConversationMessageStore
from agent_platform.domain.models import AgentEvent, MessageRequest
from agent_platform.infrastructure.redis.event_store import RedisEventStore

logger = logging.getLogger(__name__)


class ConversationOutboxDispatcher:
    """Retries accepted messages whose synchronous Redis dispatch did not finish.

    PostgreSQL is the source of truth for the acceptance record. Redis remains
    the runtime transport, so a Redis outage cannot silently discard an
    accepted client submission.
    """

    def __init__(
        self,
        *,
        message_store: ConversationMessageStore,
        coordinator: ConversationCoordinator,
        event_store: RedisEventStore,
    ) -> None:
        self._message_store = message_store
        self._coordinator = coordinator
        self._event_store = event_store

    async def run(self, stopping: asyncio.Event) -> None:
        while not stopping.is_set():
            processed = await self.drain_once()
            if not processed:
                try:
                    await asyncio.wait_for(stopping.wait(), timeout=1.0)
                except TimeoutError:
                    pass

    async def drain_once(self) -> int:
        items = await self._message_store.claim_due_outbox()
        for item in items:
            thread_id = str(item.payload["thread_id"])
            request = MessageRequest.model_validate(item.payload["request"])
            try:
                response = await self._coordinator.submit(thread_id=thread_id, request=request)
            except Exception as exc:
                delay_seconds = min(300, 2 ** min(item.attempts, 8))
                logger.exception(
                    "Conversation outbox dispatch failed",
                    extra={"outbox_id": item.id},
                )
                await self._message_store.reschedule_outbox(
                    outbox_id=item.id,
                    message_id=item.message_id,
                    detail=str(exc),
                    delay_seconds=delay_seconds,
                )
                await self._event_store.publish(
                    AgentEvent(
                        thread_id=thread_id,
                        run_id=None,
                        event_type="message_dispatch_failed",
                        payload={
                            "client_message_id": request.client_message_id,
                            "attempt": item.attempts,
                            "retry_in_seconds": delay_seconds,
                        },
                    )
                )
                continue
            await self._message_store.mark_accepted(record_id=item.message_id, response=response)
            await self._event_store.publish(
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
        return len(items)
