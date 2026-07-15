from __future__ import annotations

import asyncio
import json
import logging
import os
from collections import Counter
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
from agent_platform.core.errors import (
    ConfigurationLockedError,
    ConfigurationValidationError,
    ErrorCode,
    ResourceConflictError,
    ResourceNotFoundError,
)
from agent_platform.observability.metrics import (
    CONFIG_LOCK_CONTENTION,
    CONFIG_OPERATIONS,
)
from agent_platform.protocols.a2a.remotes import (
    A2ARemoteRegistry,
    RemoteAgentDefinition,
    RemoteAgentFile,
)
from agent_platform.security.audit import AuditService
from agent_platform.security.models import AuditActor

logger = logging.getLogger(__name__)

CONFIG_REVISION_KEY = "agent:admin:config_revision"
CONFIG_WRITE_LOCK_KEY = "agent:admin:config_write_lock"


class AgentProviderProtocol(Protocol):
    async def invalidate_all(self) -> None: ...


class AgentDefinitionValidatorProtocol(Protocol):
    def validate(self, definitions: list[AgentDefinition]) -> None: ...


class AuditServiceProtocol(Protocol):
    async def record(self, **kwargs: Any) -> None: ...


class NullAuditService:
    async def record(self, **kwargs: Any) -> None:
        del kwargs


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
    """Atomic, audited and cluster-safe file-backed configuration service."""

    def __init__(
        self,
        *,
        redis: Redis,
        definitions: FileAgentDefinitionRepository,
        validator: AgentDefinitionValidatorProtocol,
        provider: AgentProviderProtocol,
        mcp_registry: MCPServerRegistry,
        a2a_remotes: A2ARemoteRegistry,
        audit: AuditService | AuditServiceProtocol | None = None,
    ) -> None:
        self._redis = redis
        self._definitions = definitions
        self._validator = validator
        self._provider = provider
        self._mcp_registry = mcp_registry
        self._a2a_remotes = a2a_remotes
        self._audit = audit or NullAuditService()
        self._local_lock = asyncio.Lock()

    async def validate_agent(self, definition: AgentDefinition) -> AgentValidationResponse:
        definitions = [
            item
            for item in await self._definitions.list_all()
            if (item.agent_id, item.version) != (definition.agent_id, definition.version)
        ]
        definitions.append(definition)
        try:
            self._validate_definition_set(definitions)
        except (RuntimeError, ValueError) as exc:
            raise ConfigurationValidationError(str(exc)) from exc
        return AgentValidationResponse(
            valid=True,
            normalized=definition.model_dump(mode="json"),
        )

    async def save_agent(
        self,
        definition: AgentDefinition,
        *,
        overwrite: bool,
        actor: AuditActor | None = None,
    ) -> Path:
        resource_id = f"{definition.agent_id}:v{definition.version}"
        before = await self._existing_agent_payload(definition.agent_id, definition.version)
        try:
            async with self._write_lock():
                path = self._definitions.definition_path(
                    definition.agent_id,
                    definition.version,
                )
                if path.exists() and not overwrite:
                    raise ResourceConflictError(
                        f"Agent {resource_id} already exists",
                        code=ErrorCode.AGENT_ALREADY_EXISTS,
                    )
                await self.validate_agent(definition)
                self._atomic_write_json(path, definition.model_dump(mode="json"))
                await self._reload_local()
                revision = await self._touch_revision()
                logger.info(
                    "Agent definition saved",
                    extra={
                        "actor": actor.username if actor else "system",
                        "action": "agent.save",
                        "resource_type": "agent_definition",
                        "resource_id": resource_id,
                        "outcome": "success",
                    },
                )
                CONFIG_OPERATIONS.labels(
                    operation="save",
                    resource="agent_definition",
                    outcome="success",
                ).inc()
                await self._audit.record(
                    actor=actor,
                    action="agent.save",
                    resource_type="agent_definition",
                    resource_id=resource_id,
                    outcome="success",
                    before=before,
                    after=definition.model_dump(mode="json"),
                    metadata={"overwrite": overwrite, "config_revision": revision},
                )
                return path
        except Exception as exc:
            await self._record_failure(
                actor=actor,
                action="agent.save",
                resource_type="agent_definition",
                resource_id=resource_id,
                before=before,
                after=definition.model_dump(mode="json"),
                exc=exc,
            )
            raise

    async def delete_agent(
        self,
        agent_id: str,
        version: int,
        *,
        actor: AuditActor | None = None,
    ) -> None:
        resource_id = f"{agent_id}:v{version}"
        before = await self._existing_agent_payload(agent_id, version)
        try:
            async with self._write_lock():
                path = self._definitions.definition_path(agent_id, version)
                if not path.exists():
                    raise ResourceNotFoundError(
                        f"Agent {resource_id} does not exist",
                        code=ErrorCode.AGENT_NOT_FOUND,
                    )
                remaining = [
                    item
                    for item in await self._definitions.list_all()
                    if (item.agent_id, item.version) != (agent_id, version)
                ]
                if not remaining:
                    raise ResourceConflictError(
                        "At least one agent definition must remain",
                        code=ErrorCode.AGENT_LAST_DEFINITION,
                    )
                try:
                    self._validate_definition_set(remaining)
                except (RuntimeError, ValueError) as exc:
                    raise ConfigurationValidationError(str(exc)) from exc
                path.unlink()
                await self._reload_local()
                revision = await self._touch_revision()
                logger.info(
                    "Agent definition deleted",
                    extra={
                        "actor": actor.username if actor else "system",
                        "action": "agent.delete",
                        "resource_type": "agent_definition",
                        "resource_id": resource_id,
                        "outcome": "success",
                    },
                )
                CONFIG_OPERATIONS.labels(
                    operation="delete",
                    resource="agent_definition",
                    outcome="success",
                ).inc()
                await self._audit.record(
                    actor=actor,
                    action="agent.delete",
                    resource_type="agent_definition",
                    resource_id=resource_id,
                    outcome="success",
                    before=before,
                    metadata={"config_revision": revision},
                )
        except Exception as exc:
            await self._record_failure(
                actor=actor,
                action="agent.delete",
                resource_type="agent_definition",
                resource_id=resource_id,
                before=before,
                exc=exc,
            )
            raise

    async def list_mcp_servers(self) -> list[MCPServerDefinition]:
        return self._mcp_registry.list_all()

    async def save_mcp_servers(
        self,
        update: MCPServersUpdate,
        *,
        actor: AuditActor | None = None,
    ) -> None:
        before = {
            "servers": [item.model_dump(mode="json") for item in self._mcp_registry.list_all()]
        }
        after = MCPServerFile(servers=update.servers).model_dump(mode="json")
        try:
            self._ensure_unique([item.name for item in update.servers], "MCP server")
            enabled_names = {item.name for item in update.servers if item.enabled}
            for definition in await self._definitions.list_all():
                self._validate_mcp_references(definition, enabled_names)
            async with self._write_lock():
                self._atomic_write_json(self._mcp_registry.config_path, after)
                await self._reload_local()
                revision = await self._touch_revision()
            logger.info(
                "MCP configuration saved",
                extra={
                    "actor": actor.username if actor else "system",
                    "action": "mcp.save",
                    "resource_type": "mcp_configuration",
                    "resource_id": "mcp-servers",
                    "outcome": "success",
                },
            )
            CONFIG_OPERATIONS.labels(
                operation="save",
                resource="mcp_configuration",
                outcome="success",
            ).inc()
            await self._audit.record(
                actor=actor,
                action="mcp.save",
                resource_type="mcp_configuration",
                resource_id="mcp-servers",
                outcome="success",
                before=before,
                after=after,
                metadata={"config_revision": revision},
            )
        except ValueError as exc:
            wrapped = ConfigurationValidationError(
                str(exc),
                code=ErrorCode.MCP_CONFIGURATION_INVALID,
            )
            await self._record_failure(
                actor=actor,
                action="mcp.save",
                resource_type="mcp_configuration",
                resource_id="mcp-servers",
                before=before,
                after=after,
                exc=wrapped,
            )
            raise wrapped from exc
        except Exception as exc:
            await self._record_failure(
                actor=actor,
                action="mcp.save",
                resource_type="mcp_configuration",
                resource_id="mcp-servers",
                before=before,
                after=after,
                exc=exc,
            )
            raise

    async def list_a2a_remotes(self) -> list[RemoteAgentDefinition]:
        return self._a2a_remotes.list_all()

    async def save_a2a_remotes(
        self,
        update: A2ARemotesUpdate,
        *,
        actor: AuditActor | None = None,
    ) -> None:
        before = {
            "agents": [item.model_dump(mode="json") for item in self._a2a_remotes.list_all()]
        }
        after = RemoteAgentFile(agents=update.agents).model_dump(mode="json")
        try:
            self._ensure_unique(
                [item.remote_agent_id for item in update.agents],
                "remote A2A agent",
            )
            async with self._write_lock():
                self._atomic_write_json(self._a2a_remotes.config_path, after)
                await self._reload_local()
                revision = await self._touch_revision()
            logger.info(
                "A2A remote configuration saved",
                extra={
                    "actor": actor.username if actor else "system",
                    "action": "a2a.save",
                    "resource_type": "a2a_configuration",
                    "resource_id": "a2a-remotes",
                    "outcome": "success",
                },
            )
            CONFIG_OPERATIONS.labels(
                operation="save",
                resource="a2a_configuration",
                outcome="success",
            ).inc()
            await self._audit.record(
                actor=actor,
                action="a2a.save",
                resource_type="a2a_configuration",
                resource_id="a2a-remotes",
                outcome="success",
                before=before,
                after=after,
                metadata={"config_revision": revision},
            )
        except ValueError as exc:
            wrapped = ConfigurationValidationError(
                str(exc),
                code=ErrorCode.A2A_CONFIGURATION_INVALID,
            )
            await self._record_failure(
                actor=actor,
                action="a2a.save",
                resource_type="a2a_configuration",
                resource_id="a2a-remotes",
                before=before,
                after=after,
                exc=wrapped,
            )
            raise wrapped from exc
        except Exception as exc:
            await self._record_failure(
                actor=actor,
                action="a2a.save",
                resource_type="a2a_configuration",
                resource_id="a2a-remotes",
                before=before,
                after=after,
                exc=exc,
            )
            raise

    async def reload_all(self, *, actor: AuditActor | None = None) -> None:
        try:
            async with self._write_lock():
                await self._reload_local()
                revision = await self._touch_revision()
            logger.info(
                "Configuration registries reloaded",
                extra={
                    "actor": actor.username if actor else "system",
                    "action": "configuration.reload",
                    "resource_type": "configuration",
                    "resource_id": "all",
                    "outcome": "success",
                },
            )
            CONFIG_OPERATIONS.labels(
                operation="reload",
                resource="configuration",
                outcome="success",
            ).inc()
            await self._audit.record(
                actor=actor,
                action="configuration.reload",
                resource_type="configuration",
                resource_id="all",
                outcome="success",
                metadata={"config_revision": revision},
            )
        except Exception as exc:
            await self._record_failure(
                actor=actor,
                action="configuration.reload",
                resource_type="configuration",
                resource_id="all",
                exc=exc,
            )
            raise

    async def reload_if_revision_changed(self, last_revision: int) -> int:
        current = int(await self._redis.get(CONFIG_REVISION_KEY) or 0)
        if current != last_revision:
            logger.info(
                "Configuration revision changed; reloading registries",
                extra={
                    "action": "configuration.reload_revision",
                    "resource_type": "configuration",
                    "resource_id": str(current),
                    "outcome": "started",
                },
            )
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
        duplicates = sorted(
            (value for value, count in Counter(values).items() if count > 1),
            key=str,
        )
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
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            temporary.unlink(missing_ok=True)

    async def _touch_revision(self) -> int:
        return int(await self._redis.incr(CONFIG_REVISION_KEY))

    async def _existing_agent_payload(
        self,
        agent_id: str,
        version: int,
    ) -> dict[str, Any] | None:
        for item in await self._definitions.list_all():
            if item.agent_id == agent_id and item.version == version:
                return item.model_dump(mode="json")
        return None

    async def _record_failure(
        self,
        *,
        actor: AuditActor | None,
        action: str,
        resource_type: str,
        resource_id: str,
        exc: Exception,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> None:
        CONFIG_OPERATIONS.labels(
            operation=action.rsplit(".", 1)[-1],
            resource=resource_type,
            outcome="failure",
        ).inc()
        code = getattr(exc, "code", None)
        code_value = getattr(code, "value", None)
        logger.warning(
            "Configuration operation failed",
            exc_info=exc,
            extra={
                "actor": actor.username if actor else "system",
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "outcome": "failure",
            },
        )
        try:
            await self._audit.record(
                actor=actor,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome="failure",
                before=before,
                after=after,
                error_code=code_value,
                error_message=str(exc),
            )
        except Exception:
            # Audit persistence is important, but a secondary audit failure must not
            # replace the original business error returned to the caller.
            logger.exception(
                "Failed to persist configuration failure audit",
                extra={
                    "actor": actor.username if actor else "system",
                    "action": action,
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                    "outcome": "audit_failure",
                },
            )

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
                CONFIG_LOCK_CONTENTION.inc()
                logger.warning(
                    "Configuration write lock contention",
                    extra={
                        "action": "configuration.lock",
                        "resource_type": "configuration",
                        "resource_id": CONFIG_WRITE_LOCK_KEY,
                        "outcome": "failure",
                    },
                )
                raise ConfigurationLockedError(
                    "Another configuration update is in progress"
                )
            try:
                yield
            finally:
                script = """
                if redis.call('GET', KEYS[1]) == ARGV[1] then
                  return redis.call('DEL', KEYS[1])
                end
                return 0
                """
                released = await self._redis.eval(
                    script,
                    1,
                    CONFIG_WRITE_LOCK_KEY,
                    token,
                )
                if not released:
                    logger.warning(
                        "Configuration lock was no longer owned during release",
                        extra={
                            "action": "configuration.unlock",
                            "resource_type": "configuration",
                            "resource_id": CONFIG_WRITE_LOCK_KEY,
                            "outcome": "warning",
                        },
                    )
