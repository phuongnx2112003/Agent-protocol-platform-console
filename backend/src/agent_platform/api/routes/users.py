from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.security.dependencies import (
    audit_actor,
    get_container,
    require_permission,
)
from agent_platform.security.models import (
    CreateUserRequest,
    Permission,
    Principal,
    UpdateUserRequest,
    UserResponse,
)

router = APIRouter(prefix="/api/v1/admin/users", tags=["User Administration"])
Container = Annotated[ApplicationContainer, Depends(get_container)]


@router.get("", response_model=list[UserResponse])
async def list_users(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.USERS_READ))],
) -> list[UserResponse]:
    return await container.identity_service.list_users()


@router.post("", response_model=UserResponse, status_code=201)
async def create_user(
    payload: CreateUserRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.USERS_WRITE))],
) -> UserResponse:
    return await container.identity_service.create_user(
        payload,
        actor=audit_actor(request, principal),
    )


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: str,
    payload: UpdateUserRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.USERS_WRITE))],
) -> UserResponse:
    return await container.identity_service.update_user(
        user_id,
        payload,
        actor=audit_actor(request, principal),
    )
