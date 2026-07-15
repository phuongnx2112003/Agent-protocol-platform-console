from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.security.dependencies import current_principal, require_permission
from agent_platform.security.models import Permission, Principal

router = APIRouter(prefix="/api/v1/agents", tags=["Agents"])


@router.get("")
async def list_agents(
    request: Request,
    _: Annotated[Principal, Depends(current_principal)],
) -> list[dict[str, object]]:
    container: ApplicationContainer = request.app.state.container
    definitions = await container.agent_definitions.list_enabled()
    return [
        {
            "agent_id": item.agent_id,
            "version": item.version,
            "name": item.name,
            "description": item.description,
            "tools": item.tool_names,
            "mcp_servers": item.mcp.server_names,
            "middleware": [entry.name for entry in item.middleware],
            "skills": item.skills,
            "memory": item.memory,
            "backend": item.backend.kind.value,
            "subagents": [subagent.name for subagent in item.subagents],
            "registered_subagents": item.registered_subagent_names,
            "state_schema": item.state_schema_name,
            "context_schema": item.context_schema_name,
            "checkpointer": item.checkpointer_name or "default",
            "store": item.store_name,
            "cache": item.cache_name,
            "tags": item.tags,
        }
        for item in definitions
    ]


@router.get("/definitions/{agent_id}")
async def get_agent(
    agent_id: str,
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_READ))],
    version: int | None = None,
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    definition = await container.agent_definitions.get(agent_id, version)
    data = definition.model_dump(mode="json")
    data["model"].pop("api_key_secret", None)
    for subagent in data.get("subagents", []):
        model = subagent.get("model")
        if isinstance(model, dict):
            model.pop("api_key_secret", None)
    return data


@router.get("/schema")
async def get_agent_definition_schema(
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_READ))],
) -> dict[str, object]:
    return AgentDefinition.model_json_schema()


@router.get("/capabilities")
async def list_agent_capabilities(
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.PLATFORM_READ))],
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    return {
        "tools": container.tool_registry.list_names(),
        "middleware": container.middleware_registry.list_names(),
        "mcp_servers": container.mcp_registry.list_names(),
        "models": container.model_registry.list_names(),
        "response_formats": container.response_formats.list_names(),
        "state_schemas": container.state_schemas.list_names(),
        "context_schemas": container.context_schemas.list_names(),
        "checkpointers": container.checkpointer_registry.list_names(),
        "registered_subagents": container.registered_subagents.list_names(),
        "stores": container.store_registry.list_names(),
        "caches": container.cache_registry.list_names(),
        "registered_backends": container.backend_registry.list_names(),
    }


@router.get("/a2a/remotes")
async def list_remote_a2a_agents(
    request: Request,
    _: Annotated[Principal, Depends(require_permission(Permission.A2A_READ))],
) -> list[dict[str, object]]:
    container: ApplicationContainer = request.app.state.container
    return [item.model_dump(mode="json") for item in container.a2a_remotes.list()]
