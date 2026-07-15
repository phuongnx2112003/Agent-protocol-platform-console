from __future__ import annotations

import secrets

from fastapi import APIRouter, Header, Request
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from agent_platform.core.errors import AuthenticationError, AuthorizationError
from agent_platform.security.dependencies import principal_from_bearer_token
from agent_platform.security.models import Permission

router = APIRouter(tags=["Observability"])


@router.get("/metrics", include_in_schema=False)
async def metrics(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Response:
    container = request.app.state.container
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.casefold() != "bearer" or not token:
        raise AuthenticationError("Bearer authentication is required")

    scraper_token = container.settings.metrics_bearer_token
    if scraper_token and secrets.compare_digest(token, scraper_token):
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    principal = await principal_from_bearer_token(
        container=container,
        token=token,
    )
    if not principal.has(Permission.METRICS_READ):
        raise AuthorizationError(
            f"Permission {Permission.METRICS_READ.value!r} is required",
            details={"required_permission": Permission.METRICS_READ.value},
        )
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
