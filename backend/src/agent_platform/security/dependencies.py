from __future__ import annotations

import secrets
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.errors import AuthenticationError, AuthorizationError, ErrorCode
from agent_platform.security.models import ROLE_PERMISSIONS, AuditActor, Permission, Principal, Role

bearer = HTTPBearer(auto_error=False)


def get_container(request: Request) -> ApplicationContainer:
    return request.app.state.container


async def principal_from_bearer_token(
    *,
    container: ApplicationContainer,
    token: str,
) -> Principal:
    if container.settings.auth_mode in {"local", "hybrid"}:
        try:
            principal = container.token_service.principal_from_access_token(token)
            return await container.identity_service.principal_for_user(principal.user_id)
        except AuthenticationError:
            if container.settings.auth_mode == "local":
                raise
    if container.settings.auth_mode in {"oidc", "hybrid"} and container.oidc_verifier:
        return await container.oidc_verifier.principal(token)
    raise AuthenticationError(
        "Bearer token could not be validated",
        code=ErrorCode.AUTH_TOKEN_INVALID,
    )


async def current_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    x_admin_key: str | None = Header(default=None),
) -> Principal:
    container: ApplicationContainer = request.app.state.container
    token = credentials.credentials if credentials else None
    if token:
        return await principal_from_bearer_token(container=container, token=token)

    if (
        container.settings.allow_legacy_admin_key
        and container.settings.admin_api_key
        and x_admin_key
        and secrets.compare_digest(x_admin_key, container.settings.admin_api_key)
    ):
        return Principal(
            user_id="legacy-admin-key",
            username="legacy-admin-key",
            display_name="Legacy Admin Key",
            role=Role.ADMIN.value,
            permissions=ROLE_PERMISSIONS[Role.ADMIN],
            tenant_id=None,
            auth_source="legacy-key",
        )
    raise AuthenticationError("Bearer authentication is required")


def require_permission(permission: Permission) -> Callable:
    async def dependency(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> Principal:
        if not principal.has(permission):
            raise AuthorizationError(
                f"Permission {permission.value!r} is required",
                details={"required_permission": permission.value},
            )
        return principal

    return dependency


def audit_actor(request: Request, principal: Principal) -> AuditActor:
    forwarded = request.headers.get("x-forwarded-for")
    ip_address = (
        forwarded.split(",", 1)[0].strip()
        if forwarded
        else (request.client.host if request.client else None)
    )
    return AuditActor(
        user_id=principal.user_id,
        username=principal.username,
        role=principal.role,
        request_id=getattr(request.state, "request_id", None),
        ip_address=ip_address,
        user_agent=request.headers.get("user-agent"),
    )
