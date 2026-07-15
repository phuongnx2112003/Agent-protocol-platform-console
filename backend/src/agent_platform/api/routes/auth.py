from __future__ import annotations

from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.security.dependencies import current_principal, get_container
from agent_platform.security.models import LoginRequest, Principal, TokenResponse, UserResponse

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
Container = Annotated[ApplicationContainer, Depends(get_container)]


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else None


def _set_refresh_cookie(
    response: Response,
    *,
    container: ApplicationContainer,
    value: str,
) -> None:
    response.set_cookie(
        key=container.settings.refresh_cookie_name,
        value=value,
        max_age=container.settings.refresh_token_expire_days * 86_400,
        httponly=True,
        secure=container.settings.refresh_cookie_secure,
        samesite=container.settings.refresh_cookie_samesite,
        path="/api/v1/auth",
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    container: Container,
) -> TokenResponse:
    rate_identifier = f"{_client_ip(request) or 'unknown'}:{payload.username}"
    await container.login_rate_limiter.check(rate_identifier)
    token_response, refresh_token = await container.identity_service.authenticate(
        username=payload.username,
        password=payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    await container.login_rate_limiter.reset(rate_identifier)
    _set_refresh_cookie(response, container=container, value=refresh_token)
    return token_response


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    container: Container,
    refresh_token: Annotated[str | None, Cookie(alias="agent_platform_refresh")] = None,
) -> TokenResponse:
    # Cookie alias can be customized; read the configured name as the source of truth.
    token = request.cookies.get(container.settings.refresh_cookie_name) or refresh_token
    token_response, rotated_token = await container.identity_service.refresh(
        token or "",
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_refresh_cookie(response, container=container, value=rotated_token)
    return token_response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    container: Container,
) -> Response:
    await container.identity_service.logout(
        request.cookies.get(container.settings.refresh_cookie_name)
    )
    response.delete_cookie(
        container.settings.refresh_cookie_name,
        path="/api/v1/auth",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=UserResponse)
async def me(
    principal: Annotated[Principal, Depends(current_principal)],
    container: Container,
) -> UserResponse:
    if principal.auth_source == "oidc":
        from datetime import datetime

        now = datetime.now(UTC)
        return UserResponse(
            id=principal.user_id,
            username=principal.username,
            email=None,
            display_name=principal.display_name,
            role=principal.role,
            is_active=True,
            permissions=sorted(principal.permissions, key=str),
            created_at=now,
            updated_at=now,
        )
    user = await container.identity_service.get_active_user(principal.user_id)
    return container.identity_service._user_response(user)
