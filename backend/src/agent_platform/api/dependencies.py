from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, Request, status

from agent_platform.bootstrap.container import ApplicationContainer


async def require_admin(
    request: Request,
    x_admin_key: str | None = Header(default=None),
) -> ApplicationContainer:
    """Authenticate administrative APIs without exposing the configured key."""

    container: ApplicationContainer = request.app.state.container
    expected = container.settings.admin_api_key
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_API_KEY is not configured",
        )
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin API key",
        )
    return container
