from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from agent_platform.api.dependencies import require_admin
from agent_platform.application.agents.admin import (
    A2ARemotesUpdate,
    MCPServersUpdate,
    SaveAgentRequest,
)
from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.bootstrap.container import ApplicationContainer

router = APIRouter(prefix="/api/v1/admin", tags=["Administration"])
AdminContainer = Annotated[ApplicationContainer, Depends(require_admin)]


@router.get("/overview")
async def admin_overview(container: AdminContainer) -> dict[str, Any]:
    definitions = await container.agent_definitions.list_all()
    return {
        "application": container.settings.app_name,
        "config_revision": await container.config_admin.current_revision(),
        "agents": {
            "definitions": len(definitions),
            "enabled": sum(item.enabled for item in definitions),
            "identities": len({item.agent_id for item in definitions}),
        },
        "capabilities": {
            "tools": len(container.tool_registry.list_names()),
            "middleware": len(container.middleware_registry.list_names()),
            "mcp_servers": len(container.mcp_registry.list_names()),
            "models": len(container.model_registry.list_names()),
            "registered_subagents": len(container.registered_subagents.list_names()),
        },
        "protocols": {
            "a2a": container.settings.a2a_enabled,
            "ag_ui": container.settings.ag_ui_enabled,
            "a2ui": container.settings.a2ui_enabled,
        },
    }


@router.get("/agents")
async def list_all_agents(container: AdminContainer) -> list[dict[str, Any]]:
    definitions = await container.agent_definitions.list_all()
    return [item.model_dump(mode="json") for item in definitions]


@router.post("/agents/validate")
async def validate_agent_definition(
    definition: AgentDefinition,
    container: AdminContainer,
) -> dict[str, Any]:
    try:
        result = await container.config_admin.validate_agent(definition)
        return result.model_dump(mode="json")
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/agents/{agent_id}/{version}")
async def save_agent_definition(
    agent_id: str,
    version: int,
    payload: SaveAgentRequest,
    container: AdminContainer,
) -> dict[str, Any]:
    definition = payload.definition
    if definition.agent_id != agent_id or definition.version != version:
        raise HTTPException(
            status_code=422,
            detail="Path agent_id/version must match the definition payload",
        )
    try:
        path = await container.config_admin.save_agent(
            definition,
            overwrite=payload.overwrite,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "saved",
        "agent_id": agent_id,
        "version": version,
        "file": path.name,
        "config_revision": await container.config_admin.current_revision(),
    }


@router.delete(
    "/agents/{agent_id}/{version}",
    status_code=status.HTTP_200_OK,
)
async def delete_agent_definition(
    agent_id: str,
    version: int,
    container: AdminContainer,
) -> dict[str, Any]:
    try:
        await container.config_admin.delete_agent(agent_id, version)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "deleted",
        "agent_id": agent_id,
        "version": version,
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/mcp-servers")
async def list_mcp_servers(container: AdminContainer) -> dict[str, Any]:
    servers = await container.config_admin.list_mcp_servers()
    return {"servers": [item.model_dump(mode="json") for item in servers]}


@router.put("/mcp-servers")
async def save_mcp_servers(
    payload: MCPServersUpdate,
    container: AdminContainer,
) -> dict[str, Any]:
    try:
        await container.config_admin.save_mcp_servers(payload)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "saved",
        "servers": len(payload.servers),
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/a2a-remotes")
async def list_a2a_remotes(container: AdminContainer) -> dict[str, Any]:
    agents = await container.config_admin.list_a2a_remotes()
    return {"agents": [item.model_dump(mode="json") for item in agents]}


@router.put("/a2a-remotes")
async def save_a2a_remotes(
    payload: A2ARemotesUpdate,
    container: AdminContainer,
) -> dict[str, Any]:
    try:
        await container.config_admin.save_a2a_remotes(payload)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "saved",
        "agents": len(payload.agents),
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/assets")
async def list_agent_assets(container: AdminContainer) -> dict[str, list[str]]:
    root = container.settings.agent_assets_root.resolve()
    return {
        "skills": _list_relative_files(root, root / "resources" / "skills", "SKILL.md"),
        "memory": _list_relative_files(root, root / "resources" / "memory", "*.md"),
    }


@router.post("/reload")
async def reload_configuration(container: AdminContainer) -> dict[str, Any]:
    try:
        await container.config_admin.reload_all()
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "status": "reloaded",
        "config_revision": await container.config_admin.current_revision(),
    }


def _list_relative_files(root: Path, directory: Path, pattern: str) -> list[str]:
    if not directory.exists():
        return []
    return sorted(
        "/" + str(path.relative_to(root)).replace("\\", "/")
        for path in directory.rglob(pattern)
        if path.is_file()
    )
