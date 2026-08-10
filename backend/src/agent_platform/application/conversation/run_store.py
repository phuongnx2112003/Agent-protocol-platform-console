from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.domain.models import ActiveRun, RunStatus
from agent_platform.security.models import AgentRunRecord


class AgentRunStore:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def create(self, active: ActiveRun) -> None:
        now = datetime.now(UTC)
        async with self._sessions() as session:
            record = await session.get(AgentRunRecord, active.run_id)
            if record is None:
                session.add(
                    AgentRunRecord(
                        run_id=active.run_id,
                        thread_id=active.thread_id,
                        owner_id=active.owner_id,
                        status=active.status.value,
                        checkpoint_thread_id=active.checkpoint_thread_id,
                        agent_id=active.agent_id,
                        agent_version=active.agent_version,
                        heartbeat_at=now,
                        started_at=now,
                    )
                )
            else:
                record.owner_id = active.owner_id
                record.status = active.status.value
                record.heartbeat_at = now
            await session.commit()

    async def update_status(
        self, run_id: str, status: RunStatus, *, failure_detail: str | None = None
    ) -> None:
        now = datetime.now(UTC)
        async with self._sessions() as session:
            record = await session.get(AgentRunRecord, run_id)
            if record is None:
                return
            record.status = status.value
            record.heartbeat_at = now
            if status in {
                RunStatus.COMPLETED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
                RunStatus.INTERRUPTED,
                RunStatus.ORPHANED,
                RunStatus.BLOCKED,
            }:
                record.completed_at = now
            if failure_detail:
                record.failure_detail = failure_detail[:4000]
            await session.commit()

    async def touch(self, owner_id: str, run_ids: list[str]) -> None:
        if not run_ids:
            return
        async with self._sessions() as session:
            await session.execute(
                update(AgentRunRecord)
                .where(
                    AgentRunRecord.owner_id == owner_id,
                    AgentRunRecord.run_id.in_(run_ids),
                    AgentRunRecord.status.in_([RunStatus.STARTING.value, RunStatus.RUNNING.value]),
                )
                .values(heartbeat_at=datetime.now(UTC))
            )
            await session.commit()

    async def mark_expired_orphans(self, *, lease_seconds: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(seconds=lease_seconds)
        async with self._sessions() as session:
            result = await session.execute(
                update(AgentRunRecord)
                .where(
                    AgentRunRecord.status.in_([RunStatus.STARTING.value, RunStatus.RUNNING.value]),
                    AgentRunRecord.heartbeat_at < cutoff,
                )
                .values(status=RunStatus.ORPHANED.value, completed_at=datetime.now(UTC))
            )
            await session.commit()
            return int(result.rowcount or 0)
