from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_platform.observability.metrics import AUDIT_OPERATIONS
from agent_platform.security.models import (
    AuditActor,
    AuditLogRecord,
    AuditLogResponse,
)


class AuditService:
    def __init__(self, sessions: async_sessionmaker) -> None:
        self._sessions = sessions

    async def record(
        self,
        *,
        actor: AuditActor | None,
        action: str,
        resource_type: str,
        resource_id: str,
        outcome: str,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        resolved = actor or AuditActor()
        record = AuditLogRecord(
            actor_user_id=resolved.user_id,
            actor_username=resolved.username,
            actor_role=resolved.role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            request_id=resolved.request_id,
            ip_address=resolved.ip_address,
            user_agent=resolved.user_agent,
            before_data=before,
            after_data=after,
            metadata_data=metadata,
            error_code=error_code,
            error_message=error_message,
            created_at=datetime.now(UTC),
        )
        try:
            async with self._sessions() as session:
                session.add(record)
                await session.commit()
        except Exception:
            AUDIT_OPERATIONS.labels(action=action, outcome="failure").inc()
            raise
        AUDIT_OPERATIONS.labels(action=action, outcome="success").inc()

    async def list_logs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        actor_username: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        outcome: str | None = None,
    ) -> list[AuditLogResponse]:
        statement = select(AuditLogRecord)
        if actor_username:
            statement = statement.where(AuditLogRecord.actor_username == actor_username)
        if action:
            statement = statement.where(AuditLogRecord.action == action)
        if resource_type:
            statement = statement.where(AuditLogRecord.resource_type == resource_type)
        if outcome:
            statement = statement.where(AuditLogRecord.outcome == outcome)
        statement = statement.order_by(desc(AuditLogRecord.created_at)).offset(offset).limit(limit)
        async with self._sessions() as session:
            records = (await session.scalars(statement)).all()
        return [
            AuditLogResponse(
                id=item.id,
                actor_user_id=item.actor_user_id,
                actor_username=item.actor_username,
                actor_role=item.actor_role,
                action=item.action,
                resource_type=item.resource_type,
                resource_id=item.resource_id,
                outcome=item.outcome,
                request_id=item.request_id,
                ip_address=item.ip_address,
                before_data=item.before_data,
                after_data=item.after_data,
                metadata_data=item.metadata_data,
                error_code=item.error_code,
                error_message=item.error_message,
                created_at=item.created_at,
            )
            for item in records
        ]
