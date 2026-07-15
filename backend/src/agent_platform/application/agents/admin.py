from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from pydantic import BaseModel, Field
from redis.asyncio import Redis

from agent_platform.application.agents.definitions import (
    AgentDefinition,
    FileAgentDefinitionRepository,
)
from agent_platform.application.agents.mcp import (
    MCPServerDefinition,
    MCPServerFile,
    MCPServerRegistry,
)
from agent_platform.protocols.a2a.remotes import (
    A2ARemoteRegistry,
    RemoteAgentDefinition,
    RemoteAgentFile,
)

CONFIG_REVISION_KEY = "agent:admin:config_revision"
CONFIG_WRITE_LOCK_KEY = "agent:admin:config_write_lock"


class AgentProviderProtocol(Protocol):
    async def invalidate_all(self) -> None: ...


class AgentDefinitionValidatorProtocol(Protocol):
    def validate(self, definitions: list[AgentDefinition]) -> None: ...


class SaveAgentRequest(BaseModel):
    definition: AgentDefinition
    overwrite: bool = False


class AgentValidationResponse(BaseModel):
    valid: bool
    normalized: dict[str, Any]


class MCPServersUpdate(BaseModel):
    servers: list[MCPServerDefinition] = Field(default_factory=list)


class A2ARemotesUpdate(BaseModel):
    agents: list[RemoteAgentDefinition] = Field(default_factory=list)


class ConfigurationAdminService:
    """Safely edits file-backed platform configuration.

    The write operation is serialized through Redis so multiple API workers do
    not concurrently replace the same configuration files. Every successful
    write increments a shared revision. Other workers poll that revision and
    reload their local registries.
    """

    def __init__(
        self,
        *,
        redis: Redis,
        definitions: FileAgentDefinitionRepository,
        validator: AgentDefinitionValidatorProtocol,
        provider: AgentProviderProtocol,
        mcp_registry: MCPServerRegistry,
        a2a_remotes: A2ARemoteRegistry,
    ) -> None:
        self._redis = redis
        self._definitions = definitions
        self._validator = validator
        self._provider = provider
        self._mcp_registry = mcp_registry
        self._a2a_remotes = a2a_remotes
        self._local_lock = asyncio.Lock()

    async def validate_agent(self, definition: AgentDefinition) -> AgentValidationResponse:
        definitions = [
            item
            for item in await self._definitions.list_all()
            if (item.agent_id, item.version) != (definition.agent_id, definition.version)
        ]
        definitions.append(definition)
        self._validate_definition_set(definitions)
        return AgentValidationResponse(
            valid=True,
            normalized=definition.model_dump(mode="json"),
        )

    async def save_agent(
        self,
        definition: AgentDefinition,
        *,
        overwrite: bool,
    ) -> Path:
        async with self._write_lock():
            path = self._definitions.definition_path(
                definition.agent_id,
                definition.version,
            )
            if path.exists() and not overwrite:
                raise FileExistsError(
                    f"Agent {definition.agent_id!r} version {definition.version} already exists"
                )

            await self.validate_agent(definition)
            self._atomic_write_json(path, definition.model_dump(mode="json"))
            await self._reload_local()
            await self._touch_revision()
            return path

    async def delete_agent(self, agent_id: str, version: int) -> None:
        async with self._write_lock():
            path = self._definitions.definition_path(agent_id, version)
            if not path.exists():
                raise FileNotFoundError(
                    f"Agent {agent_id!r} version {version} does not exist"
                )
            remaining = [
                item
                for item in await self._definitions.list_all()
                if (item.agent_id, item.version) != (agent_id, version)
            ]
            if not remaining:
                raise ValueError("At least one agent definition must remain")
            self._validate_definition_set(remaining)
            path.unlink()
            await self._reload_local()
            await self._touch_revision()

    async def list_mcp_servers(self) -> list[MCPServerDefinition]:
        return self._mcp_registry.list_all()

    async def save_mcp_servers(self, update: MCPServersUpdate) -> None:
        self._ensure_unique([item.name for item in update.servers], "MCP server")
        enabled_names = {item.name for item in update.servers if item.enabled}
        for definition in await self._definitions.list_all():
            self._validate_mcp_references(definition, enabled_names)

        async with self._write_lock():
            self._atomic_write_json(
                self._mcp_registry.config_path,
                MCPServerFile(servers=update.servers).model_dump(mode="json"),
            )
            await self._reload_local()
            await self._touch_revision()

    async def list_a2a_remotes(self) -> list[RemoteAgentDefinition]:
        return self._a2a_remotes.list_all()

    async def save_a2a_remotes(self, update: A2ARemotesUpdate) -> None:
        self._ensure_unique(
            [item.remote_agent_id for item in update.agents],
            "remote A2A agent",
        )
        async with self._write_lock():
            self._atomic_write_json(
                self._a2a_remotes.config_path,
                RemoteAgentFile(agents=update.agents).model_dump(mode="json"),
            )
            await self._reload_local()
            await self._touch_revision()

    async def reload_all(self) -> None:
        async with self._write_lock():
            await self._reload_local()
            await self._touch_revision()

    async def reload_if_revision_changed(self, last_revision: int) -> int:
        current = int(await self._redis.get(CONFIG_REVISION_KEY) or 0)
        if current != last_revision:
            await self._reload_local()
        return current

    async def current_revision(self) -> int:
        return int(await self._redis.get(CONFIG_REVISION_KEY) or 0)

    async def _reload_local(self) -> None:
        await self._mcp_registry.load()
        await self._a2a_remotes.load()
        await self._definitions.load(validator=self._validator.validate)
        await self._provider.invalidate_all()

    def _validate_definition_set(self, definitions: list[AgentDefinition]) -> None:
        enabled = [item for item in definitions if item.enabled]
        if not enabled:
            raise ValueError("At least one enabled agent definition is required")
        self._validator.validate(enabled)
        keys = [(item.agent_id, item.version) for item in definitions]
        self._ensure_unique(keys, "agent definition")

    @staticmethod
    def _validate_mcp_references(
        definition: AgentDefinition,
        enabled_names: set[str],
    ) -> None:
        references = set(definition.mcp.server_names)
        for subagent in definition.subagents:
            references.update(subagent.mcp.server_names)
        missing = references - enabled_names
        if definition.enabled and missing:
            raise ValueError(
                f"Agent {definition.agent_id!r} references unavailable MCP servers: "
                + ", ".join(sorted(missing))
            )

    @staticmethod
    def _ensure_unique(values: list[Any], label: str) -> None:
        duplicates = sorted({value for value in values if values.count(value) > 1})
        if duplicates:
            raise ValueError(
                f"Duplicate {label} values: " + ", ".join(map(str, duplicates))
            )

    @staticmethod
    def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    async def _touch_revision(self) -> None:
        await self._redis.incr(CONFIG_REVISION_KEY)

    @asynccontextmanager
    async def _write_lock(self) -> AsyncIterator[None]:
        token = uuid4().hex
        async with self._local_lock:
            acquired = await self._redis.set(
                CONFIG_WRITE_LOCK_KEY,
                token,
                nx=True,
                ex=30,
            )
            if not acquired:
                raise RuntimeError("Another configuration update is in progress")
            try:
                yield
            finally:
                script = """
                if redis.call('GET', KEYS[1]) == ARGV[1] then
                  return redis.call('DEL', KEYS[1])
                end
                return 0
                """
                await self._redis.eval(script, 1, CONFIG_WRITE_LOCK_KEY, token)
