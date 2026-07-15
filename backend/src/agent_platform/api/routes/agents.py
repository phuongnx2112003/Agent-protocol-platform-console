from __future__ import annotations

import secrets

from fastapi import APIRouter, Header, HTTPException, Request

from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.errors import AgentDefinitionNotFoundError

router = APIRouter(prefix="/api/v1/agents", tags=["Agents"])


@router.get("")
async def list_agents(request: Request) -> list[dict[str, object]]:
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
    version: int | None = None,
) -> dict[str, object]:
    container: ApplicationContainer = request.app.state.container
    try:
        definition = await container.agent_definitions.get(agent_id, version)
    except AgentDefinitionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    data = definition.model_dump(mode="json")
    data["model"].pop("api_key_secret", None)
    for subagent in data.get("subagents", []):
        model = subagent.get("model")
        if isinstance(model, dict):
            model.pop("api_key_secret", None)
    return data


@router.post("/reload")
async def reload_agent_definitions(
    request: Request,
    x_admin_key: str | None = Header(default=None),
) -> dict[str, object]:
    """Atomically reload JSON definitions for future runs.

    Existing executions keep the already-resolved graph and version. New
    threads resolve from the reloaded immutable definitions.
    """

    container: ApplicationContainer = request.app.state.container
    expected = container.settings.admin_api_key
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_API_KEY is not configured")
    if not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Invalid admin API key")

    await container.agent_definitions.load(
        validator=container.definition_validator.validate
    )
    await container.agent_provider.invalidate_all()
    definitions = await container.agent_definitions.list_enabled()
    return {
        "status": "reloaded",
        "enabled_definitions": len(definitions),
        "agents": [
            {
                "agent_id": definition.agent_id,
                "version": definition.version,
            }
            for definition in definitions
        ],
    }


@router.get("/schema")
async def get_agent_definition_schema() -> dict[str, object]:
    """Return the complete JSON Schema for versioned agent definitions."""

    return AgentDefinition.model_json_schema()


@router.get("/capabilities")
async def list_agent_capabilities(request: Request) -> dict[str, object]:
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
async def list_remote_a2a_agents(request: Request) -> list[dict[str, object]]:
    container: ApplicationContainer = request.app.state.container
    return [item.model_dump(mode="json") for item in container.a2a_remotes.list()]
