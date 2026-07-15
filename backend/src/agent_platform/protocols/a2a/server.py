from __future__ import annotations

import warnings
from collections.abc import Callable
from dataclasses import dataclass

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import DatabaseTaskStore, InMemoryTaskStore
from a2a.server.tasks.task_store import TaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from sqlalchemy.exc import SAWarning
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from starlette.applications import Starlette
from starlette.middleware import Middleware

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.config import Settings
from agent_platform.protocols.a2a.auth import A2ABearerAuthMiddleware
from agent_platform.protocols.a2a.executor import PlatformAgentExecutor
from agent_platform.protocols.a2ui.models import A2UI_MIME_TYPE


@dataclass(slots=True)
class A2AApplicationResources:
    app: Starlette
    task_store: TaskStore
    database_engine: AsyncEngine | None = None


def create_a2a_application(
    *,
    settings: Settings,
    container_getter: Callable[[], ApplicationContainer],
) -> A2AApplicationResources:
    skill = AgentSkill(
        id="dynamic_deep_agent",
        name="Dynamic Deep Agent",
        description=(
            "Runs versioned agent definitions with tools, durable checkpoints, "
            "mid-run steering, AG-UI events and optional A2UI artifacts."
        ),
        input_modes=["text/plain"],
        output_modes=["text/plain", A2UI_MIME_TYPE],
        tags=["langgraph", "deep-agent", "a2a", "ag-ui", "a2ui"],
        examples=[
            "Analyze this architecture and produce recommendations",
            "Delegate research to a remote agent and summarize the result",
        ],
    )
    card = AgentCard(
        name=settings.a2a_agent_name,
        description=settings.a2a_agent_description,
        version="1.0.0",
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain", A2UI_MIME_TYPE],
        capabilities=AgentCapabilities(streaming=True),
        supported_interfaces=[
            AgentInterface(
                protocol_binding="JSONRPC",
                url=settings.a2a_public_url.rstrip("/"),
                protocol_version="1.0",
            )
        ],
        skills=[skill],
    )

    task_store, database_engine = _create_task_store(settings)
    handler = DefaultRequestHandler(
        agent_executor=PlatformAgentExecutor(
            container_getter=container_getter,
            default_agent_id=settings.default_agent_id,
            task_timeout_seconds=settings.a2a_task_timeout_seconds,
        ),
        task_store=task_store,
        agent_card=card,
    )
    routes = [*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")]
    middleware = []
    if settings.a2a_auth_mode == "bearer":
        middleware.append(
            Middleware(A2ABearerAuthMiddleware, tokens=settings.a2a_bearer_tokens)
        )
    return A2AApplicationResources(
        app=Starlette(routes=routes, middleware=middleware),
        task_store=task_store,
        database_engine=database_engine,
    )


def _create_task_store(settings: Settings) -> tuple[TaskStore, AsyncEngine | None]:
    if settings.a2a_task_store_backend == "memory":
        return InMemoryTaskStore(), None

    database_url = _to_async_sqlalchemy_url(
        settings.a2a_database_url or settings.postgres_url
    )
    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=settings.a2a_database_pool_size,
        max_overflow=settings.a2a_database_max_overflow,
    )
    # The current A2A SDK dynamically creates a model class for custom table
    # names and SQLAlchemy emits a harmless duplicate-class lookup warning.
    # Suppress only that exact SDK warning; database/schema errors still surface.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="This declarative base already contains a class with the same class name.*",
            category=SAWarning,
        )
        task_store = DatabaseTaskStore(
            engine=engine,
            create_table=settings.a2a_task_create_table,
            table_name=settings.a2a_task_table_name,
        )
    return task_store, engine


def _to_async_sqlalchemy_url(value: str) -> str:
    if value.startswith("postgresql+asyncpg://"):
        return value
    if value.startswith("postgresql+psycopg://"):
        return value.replace("postgresql+psycopg://", "postgresql+asyncpg://", 1)
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+asyncpg://", 1)
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql+asyncpg://", 1)
    return value
