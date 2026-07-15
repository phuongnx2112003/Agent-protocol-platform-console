from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from agent_platform.application.agents.admin import (
    A2ARemotesUpdate,
    MCPServersUpdate,
    SaveAgentRequest,
)
from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.errors import AgentPlatformError, ErrorCode
from agent_platform.security.dependencies import (
    audit_actor,
    get_container,
    require_permission,
)
from agent_platform.security.models import Permission, Principal

router = APIRouter(prefix="/api/v1/admin", tags=["Administration"])
Container = Annotated[ApplicationContainer, Depends(get_container)]


@router.get("/overview")
async def admin_overview(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.PLATFORM_READ))],
) -> dict[str, Any]:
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
async def list_all_agents(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_READ))],
) -> list[dict[str, Any]]:
    definitions = await container.agent_definitions.list_all()
    return [item.model_dump(mode="json") for item in definitions]


@router.post("/agents/validate")
async def validate_agent_definition(
    definition: AgentDefinition,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_WRITE))],
) -> dict[str, Any]:
    result = await container.config_admin.validate_agent(definition)
    return result.model_dump(mode="json")


@router.put("/agents/{agent_id}/{version}")
async def save_agent_definition(
    agent_id: str,
    version: int,
    payload: SaveAgentRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.AGENTS_WRITE))],
) -> dict[str, Any]:
    definition = payload.definition
    if definition.agent_id != agent_id or definition.version != version:
        raise AgentPlatformError(
            "Path agent_id/version must match the definition payload",
            code=ErrorCode.AGENT_ID_VERSION_MISMATCH,
            status_code=422,
        )
    path = await container.config_admin.save_agent(
        definition,
        overwrite=payload.overwrite,
        actor=audit_actor(request, principal),
    )
    return {
        "status": "saved",
        "agent_id": agent_id,
        "version": version,
        "file": path.name,
        "config_revision": await container.config_admin.current_revision(),
    }


@router.delete("/agents/{agent_id}/{version}")
async def delete_agent_definition(
    agent_id: str,
    version: int,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.AGENTS_DELETE))],
) -> dict[str, Any]:
    await container.config_admin.delete_agent(
        agent_id,
        version,
        actor=audit_actor(request, principal),
    )
    return {
        "status": "deleted",
        "agent_id": agent_id,
        "version": version,
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/mcp-servers")
async def list_mcp_servers(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MCP_READ))],
) -> dict[str, Any]:
    servers = await container.config_admin.list_mcp_servers()
    return {"servers": [item.model_dump(mode="json") for item in servers]}


@router.put("/mcp-servers")
async def save_mcp_servers(
    payload: MCPServersUpdate,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.MCP_WRITE))],
) -> dict[str, Any]:
    await container.config_admin.save_mcp_servers(
        payload,
        actor=audit_actor(request, principal),
    )
    return {
        "status": "saved",
        "servers": len(payload.servers),
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/a2a-remotes")
async def list_a2a_remotes(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.A2A_READ))],
) -> dict[str, Any]:
    agents = await container.config_admin.list_a2a_remotes()
    return {"agents": [item.model_dump(mode="json") for item in agents]}


@router.put("/a2a-remotes")
async def save_a2a_remotes(
    payload: A2ARemotesUpdate,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.A2A_WRITE))],
) -> dict[str, Any]:
    await container.config_admin.save_a2a_remotes(
        payload,
        actor=audit_actor(request, principal),
    )
    return {
        "status": "saved",
        "agents": len(payload.agents),
        "config_revision": await container.config_admin.current_revision(),
    }


@router.get("/assets")
async def list_agent_assets(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_READ))],
) -> dict[str, list[str]]:
    root = container.settings.agent_assets_root.resolve()
    return {
        "skills": _list_relative_files(root, root / "resources" / "skills", "SKILL.md"),
        "memory": _list_relative_files(root, root / "resources" / "memory", "*.md"),
    }


@router.post("/reload")
async def reload_configuration(
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.CONFIG_RELOAD))],
) -> dict[str, Any]:
    await container.config_admin.reload_all(actor=audit_actor(request, principal))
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
