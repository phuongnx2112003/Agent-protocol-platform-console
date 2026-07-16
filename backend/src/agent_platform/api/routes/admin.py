from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from agent_platform.application.agents.admin import (
    A2ARemotesUpdate,
    MCPServersUpdate,
    SaveAgentRequest,
)
from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.application.agents.model_catalog import ModelWrite, ProviderWrite
from agent_platform.application.agents.tool_catalog import ManagedToolWrite, ToolTestRequest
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


@router.get("/tools")
async def list_managed_tools(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.TOOLS_READ))],
) -> dict[str, Any]:
    tools = await container.tool_catalog.list_tools()
    return {"tools": [item.model_dump(mode="json") for item in tools]}


@router.post("/tools", status_code=status.HTTP_201_CREATED)
async def create_managed_tool(
    payload: ManagedToolWrite,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.TOOLS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.tool_catalog.save_tool(None, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await container.audit_service.record(
        actor=audit_actor(request, principal), action="tool.create", resource_type="tool",
        resource_id=result.name, outcome="success", after=_safe_tool_audit(result),
    )
    return result.model_dump(mode="json")


@router.put("/tools/{tool_id}")
async def update_managed_tool(
    tool_id: str,
    payload: ManagedToolWrite,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.TOOLS_WRITE))],
) -> dict[str, Any]:
    current = next(
        (
            item
            for item in await container.tool_catalog.list_tools()
            if item.id == tool_id
        ),
        None,
    )
    if current and (current.name != payload.name or (current.enabled and not payload.enabled)):
        if current.name in await _referenced_tools(container):
            raise HTTPException(status_code=409, detail="Tool is still used by an agent")
    try:
        result = await container.tool_catalog.save_tool(tool_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await container.agent_provider.invalidate_all()
    await container.audit_service.record(
        actor=audit_actor(request, principal), action="tool.update", resource_type="tool",
        resource_id=result.name, outcome="success",
        before=_safe_tool_audit(current) if current else None, after=_safe_tool_audit(result),
    )
    return result.model_dump(mode="json")


@router.post("/tools/{tool_id}/test")
async def test_managed_tool(
    tool_id: str,
    payload: ToolTestRequest,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.TOOLS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.tool_catalog.test_tool(tool_id, payload.input)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await container.audit_service.record(
        actor=audit_actor(request, principal), action="tool.test", resource_type="tool",
        resource_id=tool_id, outcome="success", metadata={"duration_ms": result["duration_ms"]},
    )
    return result


@router.delete("/tools/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_managed_tool(
    tool_id: str,
    request: Request,
    container: Container,
    principal: Annotated[Principal, Depends(require_permission(Permission.TOOLS_WRITE))],
) -> None:
    current = next(
        (
            item
            for item in await container.tool_catalog.list_tools()
            if item.id == tool_id
        ),
        None,
    )
    if current and current.name in await _referenced_tools(container):
        raise HTTPException(status_code=409, detail="Tool is still used by an agent")
    await container.tool_catalog.delete_tool(tool_id)
    await container.agent_provider.invalidate_all()
    await container.audit_service.record(
        actor=audit_actor(request, principal), action="tool.delete", resource_type="tool",
        resource_id=current.name if current else tool_id, outcome="success",
        before=_safe_tool_audit(current) if current else None,
    )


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


@router.get("/llm/providers")
async def list_llm_providers(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_READ))],
) -> dict[str, Any]:
    providers = await container.model_catalog.list_providers()
    return {"providers": [item.model_dump(mode="json") for item in providers]}


@router.post("/llm/providers", status_code=status.HTTP_201_CREATED)
async def create_llm_provider(
    payload: ProviderWrite,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.model_catalog.save_provider(None, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result.model_dump(mode="json")


@router.put("/llm/providers/{provider_id}")
async def update_llm_provider(
    provider_id: str,
    payload: ProviderWrite,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.model_catalog.save_provider(provider_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await container.agent_provider.invalidate_all()
    return result.model_dump(mode="json")


@router.post("/llm/providers/{provider_id}/test")
async def test_llm_provider(
    provider_id: str,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> dict[str, Any]:
    try:
        return await container.model_catalog.test_provider(provider_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/llm/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_provider(
    provider_id: str,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> None:
    models = [
        item for item in await container.model_catalog.list_models()
        if item.provider_id == provider_id
    ]
    referenced = await _referenced_registered_models(container)
    blocked = sorted(item.registry_name for item in models if item.registry_name in referenced)
    if blocked:
        raise HTTPException(
            status_code=409,
            detail="Provider models are still used by agents: " + ", ".join(blocked),
        )
    await container.model_catalog.delete_provider(provider_id)
    await container.agent_provider.invalidate_all()


@router.get("/llm/models")
async def list_llm_models(
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_READ))],
) -> dict[str, Any]:
    models = await container.model_catalog.list_models()
    return {"models": [item.model_dump(mode="json") for item in models]}


@router.post("/llm/models", status_code=status.HTTP_201_CREATED)
async def create_llm_model(
    payload: ModelWrite,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.model_catalog.save_model(None, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result.model_dump(mode="json")


@router.put("/llm/models/{model_id}")
async def update_llm_model(
    model_id: str,
    payload: ModelWrite,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> dict[str, Any]:
    try:
        result = await container.model_catalog.save_model(model_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await container.agent_provider.invalidate_all()
    return result.model_dump(mode="json")


@router.delete("/llm/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_llm_model(
    model_id: str,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.MODELS_WRITE))],
) -> None:
    model = next(
        (item for item in await container.model_catalog.list_models() if item.id == model_id),
        None,
    )
    if model and model.registry_name in await _referenced_registered_models(container):
        raise HTTPException(status_code=409, detail="Model is still used by an agent")
    await container.model_catalog.delete_model(model_id)
    await container.agent_provider.invalidate_all()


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


async def _referenced_registered_models(container: ApplicationContainer) -> set[str]:
    values: set[str] = set()
    for definition in await container.agent_definitions.list_all():
        if definition.model.registry_name:
            values.add(definition.model.registry_name)
        for subagent in definition.subagents:
            if subagent.model and subagent.model.registry_name:
                values.add(subagent.model.registry_name)
    return values


async def _referenced_tools(container: ApplicationContainer) -> set[str]:
    values: set[str] = set()
    for definition in await container.agent_definitions.list_all():
        values.update(definition.tool_names)
        for subagent in definition.subagents:
            values.update(subagent.tool_names)
    return values


def _safe_tool_audit(tool: Any) -> dict[str, Any]:
    data = tool.model_dump(mode="json")
    data.pop("api_key_hint", None)
    return data
