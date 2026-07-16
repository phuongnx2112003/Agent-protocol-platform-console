from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_platform.api.routes.a2ui import router as a2ui_router
from agent_platform.api.routes.admin import router as admin_router
from agent_platform.api.routes.agents import router as agents_router
from agent_platform.api.routes.audit import router as audit_router
from agent_platform.api.routes.auth import router as auth_router
from agent_platform.api.routes.chat import router as chat_router
from agent_platform.api.routes.health import router as health_router
from agent_platform.api.routes.roles import router as roles_router
from agent_platform.api.routes.users import router as users_router
from agent_platform.bootstrap.lifespan import application_lifespan
from agent_platform.core.config import get_settings
from agent_platform.core.error_handlers import install_error_handlers
from agent_platform.observability.logging import configure_logging
from agent_platform.observability.middleware import RequestContextMiddleware
from agent_platform.observability.routes import router as metrics_router
from agent_platform.protocols.a2a.server import create_a2a_application
from agent_platform.protocols.ag_ui.router import router as ag_ui_router


def create_application() -> FastAPI:
    settings = get_settings()
    configure_logging(level=settings.log_level, json_enabled=settings.json_logging)
    app = FastAPI(
        title="Agent Protocol Platform",
        version="1.0.0",
        lifespan=application_lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins or ["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    install_error_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(agents_router)
    app.include_router(admin_router)
    app.include_router(users_router)
    app.include_router(roles_router)
    app.include_router(audit_router)
    if settings.metrics_enabled:
        app.include_router(metrics_router)
    if settings.a2ui_enabled:
        app.include_router(a2ui_router)
    if settings.ag_ui_enabled:
        app.include_router(ag_ui_router)
    if settings.a2a_enabled:
        a2a_resources = create_a2a_application(
            settings=settings,
            container_getter=lambda: app.state.container,
        )
        app.state.a2a_resources = a2a_resources
        app.mount(settings.a2a_mount_path, a2a_resources.app)
    return app
