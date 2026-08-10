from __future__ import annotations

from fastapi import APIRouter, Request

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.config import get_settings

router = APIRouter(tags=["System"])


@router.get("/health")
async def health() -> dict[str, object]:
    """Process liveness probe; does not depend on downstream services."""
    settings = get_settings()
    return {
        "status": "ok",
        "protocols": {
            "a2a": settings.a2a_enabled,
            "ag_ui": settings.ag_ui_enabled,
            "a2ui": settings.a2ui_enabled,
        },
    }


@router.get("/ready")
async def ready(request: Request) -> dict[str, object]:
    """Readiness probe covering the durable dependencies used by the API."""
    container: ApplicationContainer = request.app.state.container
    await container.redis.ping()
    await container.security_database.ping()
    definitions = await container.agent_definitions.list_all()
    return {
        "status": "ready",
        "dependencies": {
            "redis": "ok",
            "postgres": "ok",
            "agent_definitions": len(definitions),
        },
        "worker": container.worker.health(),
        "protocols": {
            "a2a": container.settings.a2a_enabled,
            "ag_ui": container.settings.ag_ui_enabled,
            "a2ui": container.settings.a2ui_enabled,
        },
    }
