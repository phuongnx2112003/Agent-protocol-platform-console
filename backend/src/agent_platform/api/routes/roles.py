from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.security.dependencies import audit_actor, get_container, require_permission
from agent_platform.security.models import (
    CreateRoleRequest,
    Permission,
    Principal,
    RoleResponse,
    UpdateRoleRequest,
)

router = APIRouter(prefix="/api/v1/admin/roles", tags=["Role Administration"])
Container = Annotated[ApplicationContainer, Depends(get_container)]


@router.get("", response_model=list[RoleResponse])
async def list_roles(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.ROLES_READ))],
) -> list[RoleResponse]:
    return await container.identity_service.list_roles()


@router.get("/permissions")
async def list_permissions(
    _: Annotated[Principal, Depends(require_permission(Permission.ROLES_READ))],
) -> dict[str, list[dict[str, Any]]]:
    return {
        "permissions": [
            {
                "value": permission.value,
                "group": permission.value.split(":", 1)[0],
                "action": permission.value.split(":", 1)[1],
            }
            for permission in Permission
        ]
    }


@router.post("", response_model=RoleResponse, status_code=status.HTTP_201_CREATED)
async def create_role(
    payload: CreateRoleRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.ROLES_WRITE))],
) -> RoleResponse:
    return await container.identity_service.create_role(
        payload, actor=audit_actor(request, principal)
    )


@router.put("/{slug}", response_model=RoleResponse)
async def update_role(
    slug: str,
    payload: UpdateRoleRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.ROLES_WRITE))],
) -> RoleResponse:
    return await container.identity_service.update_role(
        slug, payload, actor=audit_actor(request, principal)
    )


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_role(
    slug: str,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.ROLES_WRITE))],
) -> None:
    await container.identity_service.delete_role(
        slug, actor=audit_actor(request, principal)
    )
