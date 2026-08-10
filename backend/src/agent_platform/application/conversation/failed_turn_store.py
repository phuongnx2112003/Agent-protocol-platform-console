from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.domain.models import PendingTurn
from agent_platform.security.models import FailedTurnRecord


class FailedTurnStore:
    """PostgreSQL source of truth for a thread's recoverable failed turn."""

    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def record(
        self,
        *,
        thread_id: str,
        run_id: str | None,
        turn: PendingTurn,
        failure_code: str | None = None,
        failure_detail: str | None = None,
    ) -> None:
        now = datetime.now(UTC)
        async with self._sessions() as session:
            record = await session.scalar(
                select(FailedTurnRecord)
                .where(FailedTurnRecord.thread_id == thread_id)
                .with_for_update()
            )
            if record is None:
                session.add(
                    FailedTurnRecord(
                        id=str(uuid4()),
                        thread_id=thread_id,
                        run_id=run_id,
                        turn_data=turn.model_dump(mode="json"),
                        failure_code=failure_code,
                        failure_detail=(failure_detail or "")[:4000] or None,
                        attempts=1,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                record.run_id = run_id
                record.turn_data = turn.model_dump(mode="json")
                record.failure_code = failure_code
                record.failure_detail = (failure_detail or "")[:4000] or None
                record.attempts += 1
                record.updated_at = now
            await session.commit()

    async def get(self, *, thread_id: str) -> PendingTurn | None:
        async with self._sessions() as session:
            record = await session.scalar(
                select(FailedTurnRecord).where(FailedTurnRecord.thread_id == thread_id)
            )
            return PendingTurn.model_validate(record.turn_data) if record is not None else None

    async def clear(self, *, thread_id: str) -> None:
        async with self._sessions() as session:
            await session.execute(
                delete(FailedTurnRecord).where(FailedTurnRecord.thread_id == thread_id)
            )
            await session.commit()
