from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.domain.models import MessageRequest, MessageResponse
from agent_platform.security.models import ConversationMessageRecord, ConversationOutboxRecord


@dataclass(frozen=True, slots=True)
class OutboxItem:
    id: str
    message_id: str
    payload: dict
    attempts: int


class ConversationMessageStore:
    """Durable acceptance records used for request idempotency and dispatch recovery."""

    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def get(
        self, *, thread_id: str, client_message_id: str
    ) -> ConversationMessageRecord | None:
        async with self._sessions() as session:
            return await session.scalar(
                select(ConversationMessageRecord).where(
                    ConversationMessageRecord.thread_id == thread_id,
                    ConversationMessageRecord.client_message_id == client_message_id,
                )
            )

    async def reserve(
        self, *, thread_id: str, request: MessageRequest
    ) -> tuple[ConversationMessageRecord, bool]:
        now = datetime.now(UTC)
        record = ConversationMessageRecord(
            id=str(uuid4()),
            thread_id=thread_id,
            client_message_id=request.client_message_id,
            content=request.content,
            mode_requested=request.mode.value,
            status="processing",
            created_at=now,
            updated_at=now,
        )
        outbox = ConversationOutboxRecord(
            id=str(uuid4()),
            message_id=record.id,
            payload={"thread_id": thread_id, "request": request.model_dump(mode="json")},
            status="pending",
            attempts=0,
            available_at=now,
            created_at=now,
            updated_at=now,
        )
        async with self._sessions() as session:
            try:
                session.add_all([record, outbox])
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await session.scalar(
                    select(ConversationMessageRecord).where(
                        ConversationMessageRecord.thread_id == thread_id,
                        ConversationMessageRecord.client_message_id == request.client_message_id,
                    )
                )
                if existing is None:
                    raise
                return existing, False
        return record, True

    async def mark_accepted(self, *, record_id: str, response: MessageResponse) -> None:
        now = datetime.now(UTC)
        async with self._sessions() as session:
            record = await session.get(ConversationMessageRecord, record_id)
            if record is None:
                return
            record.status = "accepted"
            record.acceptance_action = response.action
            record.run_id = response.active_run_id
            record.command_id = response.command_id
            record.response_data = response.model_dump(mode="json")
            record.updated_at = now
            outbox = await session.scalar(
                select(ConversationOutboxRecord).where(
                    ConversationOutboxRecord.message_id == record_id
                )
            )
            if outbox is not None:
                outbox.status = "dispatched"
                outbox.updated_at = now
            await session.commit()

    async def mark_failed(self, *, record_id: str, detail: str) -> None:
        async with self._sessions() as session:
            record = await session.get(ConversationMessageRecord, record_id)
            if record is not None:
                record.status = "dispatch_failed"
                record.failure_detail = detail[:4000]
                record.updated_at = datetime.now(UTC)
                outbox = await session.scalar(
                    select(ConversationOutboxRecord).where(
                        ConversationOutboxRecord.message_id == record_id
                    )
                )
                if outbox is not None:
                    outbox.status = "pending"
                    outbox.available_at = datetime.now(UTC)
                    outbox.updated_at = datetime.now(UTC)
                await session.commit()

    async def claim_for_dispatch(self, *, record_id: str) -> bool:
        """Claim a newly accepted message before its synchronous dispatch.

        The same claim protocol is used by the background dispatcher, so a
        slow request cannot be dispatched concurrently by another API replica.
        """
        async with self._sessions() as session:
            outbox = await session.scalar(
                select(ConversationOutboxRecord)
                .where(ConversationOutboxRecord.message_id == record_id)
                .with_for_update()
            )
            if outbox is None or outbox.status != "pending":
                return False
            outbox.status = "processing"
            outbox.attempts += 1
            outbox.updated_at = datetime.now(UTC)
            await session.commit()
            return True

    async def claim_due_outbox(
        self, *, limit: int = 25, stale_after_seconds: int = 60
    ) -> list[OutboxItem]:
        now = datetime.now(UTC)
        stale_before = now - timedelta(seconds=stale_after_seconds)
        async with self._sessions() as session:
            rows = list(
                (
                    await session.scalars(
                        select(ConversationOutboxRecord)
                        .where(
                            or_(
                                and_(
                                    ConversationOutboxRecord.status == "pending",
                                    ConversationOutboxRecord.available_at <= now,
                                ),
                                and_(
                                    ConversationOutboxRecord.status == "processing",
                                    ConversationOutboxRecord.updated_at <= stale_before,
                                ),
                            )
                        )
                        .order_by(ConversationOutboxRecord.available_at)
                        .limit(limit)
                        .with_for_update(skip_locked=True)
                    )
                ).all()
            )
            for row in rows:
                row.status = "processing"
                row.attempts += 1
                row.updated_at = now
            await session.commit()
            return [
                OutboxItem(
                    id=row.id,
                    message_id=row.message_id,
                    payload=dict(row.payload),
                    attempts=row.attempts,
                )
                for row in rows
            ]

    async def reschedule_outbox(
        self,
        *,
        outbox_id: str,
        message_id: str,
        detail: str,
        delay_seconds: int,
    ) -> None:
        now = datetime.now(UTC)
        async with self._sessions() as session:
            outbox = await session.get(ConversationOutboxRecord, outbox_id)
            record = await session.get(ConversationMessageRecord, message_id)
            if outbox is not None:
                outbox.status = "pending"
                outbox.available_at = now + timedelta(seconds=delay_seconds)
                outbox.updated_at = now
            if record is not None:
                record.status = "dispatch_failed"
                record.failure_detail = detail[:4000]
                record.updated_at = now
            await session.commit()

    @staticmethod
    def response_from(record: ConversationMessageRecord) -> MessageResponse | None:
        if not record.response_data:
            return None
        return MessageResponse.model_validate(record.response_data)
