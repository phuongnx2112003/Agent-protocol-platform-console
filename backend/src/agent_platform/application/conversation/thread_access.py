from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.core.errors import AuthorizationError, ResourceNotFoundError
from agent_platform.security.models import ConversationThreadRecord, Principal


class ThreadAccessService:
    """Durable ownership and access checks for conversation threads."""

    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def create(
        self,
        *,
        principal: Principal,
        agent_id: str,
        agent_version: int,
        thread_id: str | None = None,
    ) -> ConversationThreadRecord:
        now = datetime.now(UTC)
        record = ConversationThreadRecord(
            id=thread_id or str(uuid4()),
            owner_user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            agent_id=agent_id,
            agent_version=agent_version,
            created_at=now,
            updated_at=now,
        )
        async with self._sessions() as session:
            session.add(record)
            await session.commit()
            await session.refresh(record)
        return record

    async def get(self, thread_id: str) -> ConversationThreadRecord | None:
        async with self._sessions() as session:
            return await session.get(ConversationThreadRecord, thread_id)

    async def list_for(self, principal: Principal) -> list[ConversationThreadRecord]:
        async with self._sessions() as session:
            query = select(ConversationThreadRecord).where(
                ConversationThreadRecord.deleted_at.is_(None)
            )
            if principal.role != "admin":
                query = query.where(ConversationThreadRecord.owner_user_id == principal.user_id)
                if principal.tenant_id is not None:
                    query = query.where(ConversationThreadRecord.tenant_id == principal.tenant_id)
            query = query.order_by(ConversationThreadRecord.updated_at.desc()).limit(100)
            return list((await session.scalars(query)).all())

    async def require_read(self, thread_id: str, principal: Principal) -> ConversationThreadRecord:
        return await self._require(thread_id, principal, write=False)

    async def require_write(self, thread_id: str, principal: Principal) -> ConversationThreadRecord:
        return await self._require(thread_id, principal, write=True)

    async def mark_deleted(self, thread_id: str, principal: Principal) -> None:
        record = await self._require(thread_id, principal, write=True)
        async with self._sessions() as session:
            stored = await session.get(ConversationThreadRecord, record.id)
            if stored is not None:
                stored.deleted_at = datetime.now(UTC)
                stored.status = "deleted"
                stored.updated_at = datetime.now(UTC)
                await session.commit()

    async def _require(
        self, thread_id: str, principal: Principal, *, write: bool
    ) -> ConversationThreadRecord:
        record = await self.get(thread_id)
        if record is None or record.deleted_at is not None:
            raise ResourceNotFoundError("Conversation thread does not exist")
        if principal.role == "admin":
            return record
        same_owner = record.owner_user_id == principal.user_id
        same_tenant = principal.tenant_id is None or record.tenant_id == principal.tenant_id
        if not same_owner or not same_tenant:
            raise AuthorizationError(
                "You do not have access to this conversation thread",
                details={"thread_id": thread_id, "operation": "write" if write else "read"},
            )
        return record
