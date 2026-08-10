from __future__ import annotations

import re
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status

from agent_platform.application.agents.admin import (
    A2ARemotesUpdate,
    MCPServersUpdate,
    SaveAgentRequest,
)
from agent_platform.application.agents.definitions import AgentDefinition, MCPDefinition
from agent_platform.application.agents.mcp import MCPToolProvider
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
MAX_SKILL_ZIP_BYTES = 10 * 1024 * 1024
MAX_SKILL_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_SKILL_MEMBERS = 200
MAX_SKILL_MEMBER_BYTES = 5 * 1024 * 1024
MAX_SKILL_PATH_DEPTH = 10


class MCPToolsResolveRequest(MCPDefinition):
    """MCP selection used by the editor to discover tools before saving an agent."""


@router.post("/mcp-tools/resolve")
async def resolve_mcp_tools(
    payload: MCPToolsResolveRequest,
    container: Container,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_WRITE))],
) -> dict[str, Any]:
    try:
        resolved = await MCPToolProvider(container.mcp_registry).resolve(
            payload.model_copy(update={"tool_allowlist": [], "tool_denylist": []})
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"MCP process command is not available in the API container: {exc.filename}",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unable to start MCP server: {exc}",
        ) from exc
    return {
        "tools": sorted(
            {getattr(tool, "name", "") for tool in resolved.tools if getattr(tool, "name", "")}
        )
    }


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
        actor=audit_actor(request, principal),
        action="tool.create",
        resource_type="tool",
        resource_id=result.name,
        outcome="success",
        after=_safe_tool_audit(result),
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
        (item for item in await container.tool_catalog.list_tools() if item.id == tool_id),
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
        actor=audit_actor(request, principal),
        action="tool.update",
        resource_type="tool",
        resource_id=result.name,
        outcome="success",
        before=_safe_tool_audit(current) if current else None,
        after=_safe_tool_audit(result),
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
        actor=audit_actor(request, principal),
        action="tool.test",
        resource_type="tool",
        resource_id=tool_id,
        outcome="success",
        metadata={"duration_ms": result["duration_ms"]},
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
        (item for item in await container.tool_catalog.list_tools() if item.id == tool_id),
        None,
    )
    if current and current.name in await _referenced_tools(container):
        raise HTTPException(status_code=409, detail="Tool is still used by an agent")
    await container.tool_catalog.delete_tool(tool_id)
    await container.agent_provider.invalidate_all()
    await container.audit_service.record(
        actor=audit_actor(request, principal),
        action="tool.delete",
        resource_type="tool",
        resource_id=current.name if current else tool_id,
        outcome="success",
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
        item
        for item in await container.model_catalog.list_models()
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


@router.post("/assets/skills")
async def upload_skill(
    name: str = Form(...),
    file: UploadFile = File(...),
    container: Container = None,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_WRITE))] = None,
) -> dict[str, str]:
    """Upload a SKILL.md into the allowlisted agent skill assets."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise HTTPException(
            status_code=422, detail="Skill name must use lowercase letters, numbers, _ or -"
        )
    filename = Path(file.filename or "").name
    if filename.lower().endswith(".zip"):
        content = await file.read()
        if len(content) > MAX_SKILL_ZIP_BYTES:
            raise HTTPException(status_code=413, detail="Skill package must be 10 MiB or smaller")
        try:
            archive = zipfile.ZipFile(BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=422, detail="Invalid skill ZIP package") from exc
        members = [item for item in archive.infolist() if not item.is_dir()]
        if len(members) > MAX_SKILL_MEMBERS:
            raise HTTPException(status_code=422, detail="Skill package contains too many files")
        total_size = 0
        for item in members:
            parts = Path(item.filename).parts
            if len(parts) > MAX_SKILL_PATH_DEPTH:
                raise HTTPException(status_code=422, detail="Skill package path is too deep")
            if item.file_size > MAX_SKILL_MEMBER_BYTES:
                raise HTTPException(status_code=422, detail="Skill package member is too large")
            if item.compress_size and item.file_size / item.compress_size > 100:
                raise HTTPException(
                    status_code=422, detail="Skill package compression ratio is unsafe"
                )
            # ZIP external attributes identify Unix symlinks. Do not materialize them.
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise HTTPException(
                    status_code=422, detail="Symlinks are not allowed in skill packages"
                )
            total_size += item.file_size
        if total_size > MAX_SKILL_UNCOMPRESSED_BYTES:
            raise HTTPException(
                status_code=422, detail="Skill package expands beyond the allowed size"
            )
        if not any(Path(item.filename).name == "SKILL.md" for item in members):
            raise HTTPException(status_code=422, detail="Skill package must contain SKILL.md")
    elif filename != "SKILL.md":
        raise HTTPException(status_code=422, detail="Upload SKILL.md or a ZIP skill package")
    else:
        content = await file.read()
        if len(content) > 1_048_576:
            raise HTTPException(status_code=413, detail="Skill file must be 1 MiB or smaller")
    root = (container.settings.agent_assets_root / "resources" / "skills" / name).resolve()
    assets_root = (container.settings.agent_assets_root / "resources" / "skills").resolve()
    root.relative_to(assets_root)
    root.mkdir(parents=True, exist_ok=True)
    if filename.lower().endswith(".zip"):
        for member in archive.infolist():
            target = (root / member.filename).resolve()
            target.relative_to(root)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(member))
    else:
        (root / "SKILL.md").write_bytes(content)
    return {"path": f"/resources/skills/{name}/SKILL.md", "name": name}


@router.post("/assets/memory")
async def upload_memory(
    file: UploadFile = File(...),
    container: Container = None,
    _: Annotated[Principal, Depends(require_permission(Permission.AGENTS_WRITE))] = None,
) -> dict[str, str]:
    """Upload a static memory markdown file."""
    filename = Path(file.filename or "").name
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,127}\.md", filename.lower()):
        raise HTTPException(status_code=422, detail="Memory file must use a safe .md filename")
    content = await file.read()
    if len(content) > 2_097_152:
        raise HTTPException(status_code=413, detail="Memory file must be 2 MiB or smaller")
    root = (container.settings.agent_assets_root / "resources" / "memory").resolve()
    root.mkdir(parents=True, exist_ok=True)
    (root / filename).write_bytes(content)
    return {"path": f"/resources/memory/{filename}", "name": filename}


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
