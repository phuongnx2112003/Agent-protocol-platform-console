from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.security.models import AgentInterruptRecord


class InterruptStore:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def create(self, *, thread_id: str, run_id: str, value: object) -> None:
        async with self._sessions() as session:
            await session.execute(
                update(AgentInterruptRecord)
                .where(
                    AgentInterruptRecord.thread_id == thread_id,
                    AgentInterruptRecord.status == "pending",
                )
                .values(status="superseded", resolved_at=datetime.now(UTC))
            )
            session.add(
                AgentInterruptRecord(
                    id=str(uuid4()),
                    thread_id=thread_id,
                    run_id=run_id,
                    action_schema=value if isinstance(value, dict) else {"value": value},
                    status="pending",
                    created_at=datetime.now(UTC),
                )
            )
            await session.commit()

    async def pending(
        self, *, thread_id: str, run_id: str | None = None
    ) -> AgentInterruptRecord | None:
        async with self._sessions() as session:
            query = select(AgentInterruptRecord).where(
                AgentInterruptRecord.thread_id == thread_id,
                AgentInterruptRecord.status == "pending",
            )
            if run_id is not None:
                query = query.where(AgentInterruptRecord.run_id == run_id)
            return await session.scalar(query.order_by(AgentInterruptRecord.created_at.desc()))

    async def resolve(self, *, interrupt_id: str, user_id: str) -> bool:
        async with self._sessions() as session:
            result = await session.execute(
                update(AgentInterruptRecord)
                .where(
                    AgentInterruptRecord.id == interrupt_id,
                    AgentInterruptRecord.status == "pending",
                )
                .values(
                    status="resolved",
                    resolved_at=datetime.now(UTC),
                    resolved_by=user_id,
                )
            )
            await session.commit()
            return bool(result.rowcount)
