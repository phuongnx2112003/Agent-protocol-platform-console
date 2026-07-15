from fastapi import APIRouter, Request

from agent_platform.bootstrap.container import ApplicationContainer

router = APIRouter(tags=["System"])


@router.get("/health")
async def health(request: Request) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    await container.redis.ping()
    return {
        "status": "ok",
        "protocols": {
            "a2a": container.settings.a2a_enabled,
            "ag_ui": container.settings.ag_ui_enabled,
            "a2ui": container.settings.a2ui_enabled,
        },
    }
