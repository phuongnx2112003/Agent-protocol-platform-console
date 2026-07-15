from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.security.dependencies import get_container, require_permission
from agent_platform.security.models import AuditLogResponse, Permission, Principal

router = APIRouter(prefix="/api/v1/admin/audit-logs", tags=["Audit"])
Container = Annotated[ApplicationContainer, Depends(get_container)]


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.AUDIT_READ))],
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor_username: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    outcome: str | None = None,
) -> list[AuditLogResponse]:
    return await container.audit_service.list_logs(
        limit=limit,
        offset=offset,
        actor_username=actor_username,
        action=action,
        resource_type=resource_type,
        outcome=outcome,
    )
