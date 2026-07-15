from __future__ import annotations

from collections.abc import Callable

from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from starlette.applications import Starlette

from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.config import Settings
from agent_platform.protocols.a2a.executor import PlatformAgentExecutor
from agent_platform.protocols.a2ui.models import A2UI_MIME_TYPE


def create_a2a_application(
    *,
    settings: Settings,
    container_getter: Callable[[], ApplicationContainer],
) -> Starlette:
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
        version="0.2.0",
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
    handler = DefaultRequestHandler(
        agent_executor=PlatformAgentExecutor(
            container_getter=container_getter,
            default_agent_id=settings.default_agent_id,
            task_timeout_seconds=settings.a2a_task_timeout_seconds,
        ),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    routes = [*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")]
    return Starlette(routes=routes)
