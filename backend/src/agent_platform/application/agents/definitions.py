from __future__ import annotations

import json
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

from agent_platform.core.errors import AgentDefinitionNotFoundError


class ModelAdapter(StrEnum):
    OPENAI_COMPATIBLE = "openai_compatible"
    OLLAMA_NATIVE = "ollama_native"


class ModelDefinition(BaseModel):
    registry_name: str | None = Field(default=None, min_length=1)
    adapter: ModelAdapter = ModelAdapter.OPENAI_COMPATIBLE
    model_name: str | None = Field(default=None, min_length=1)
    base_url: HttpUrl | None = None
    api_path: str = Field(default="/api/chat", min_length=1)
    api_key_secret: str | None = Field(default=None, min_length=1)
    api_key_header: str = Field(default="Authorization", min_length=1)
    api_key_prefix: str = "Bearer "
    headers: dict[str, str] = Field(default_factory=dict)
    headers_from_secrets: dict[str, str] = Field(default_factory=dict)
    enable_thinking: bool = False
    timeout_seconds: float = Field(default=120.0, gt=0, le=900)
    max_retries: int = Field(default=2, ge=0, le=10)
    temperature: float | None = Field(default=None, ge=0, le=2)
    extra: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_source(self) -> ModelDefinition:
        if self.registry_name is not None:
            configured_fields = [
                self.model_name is not None,
                self.base_url is not None,
                self.api_key_secret is not None,
                bool(self.headers),
                bool(self.headers_from_secrets),
            ]
            if any(configured_fields):
                raise ValueError(
                    "Registered models must not also configure direct provider fields"
                )
            return self

        if self.model_name is None:
            raise ValueError("model_name is required when registry_name is not set")

        if self.adapter == ModelAdapter.OPENAI_COMPATIBLE and self.api_key_secret is None:
            raise ValueError(
                "api_key_secret is required for OpenAI-compatible model configuration"
            )

        if self.adapter == ModelAdapter.OLLAMA_NATIVE and self.base_url is None:
            raise ValueError("base_url is required for ollama_native model configuration")

        return self


class NamedComponentDefinition(BaseModel):
    """References a server-side registered component and its validated config."""

    name: str = Field(min_length=1, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
    config: dict[str, Any] = Field(default_factory=dict)


class MCPDefinition(BaseModel):
    server_names: list[str] = Field(default_factory=list)
    tool_allowlist: list[str] = Field(default_factory=list)
    tool_denylist: list[str] = Field(default_factory=list)
    handle_tool_errors: bool = True
    tool_name_prefix: bool = False

    @model_validator(mode="after")
    def validate_tool_filters(self) -> MCPDefinition:
        overlap = set(self.tool_allowlist) & set(self.tool_denylist)
        if overlap:
            raise ValueError(
                "MCP tool_allowlist and tool_denylist overlap: "
                + ", ".join(sorted(overlap))
            )
        return self


class FilesystemPermissionDefinition(BaseModel):
    operations: list[Literal["read", "write"]] = Field(min_length=1)
    paths: list[str] = Field(min_length=1)
    mode: Literal["allow", "deny", "interrupt"] = "allow"


class InterruptRuleDefinition(BaseModel):
    allowed_decisions: list[Literal["approve", "edit", "reject", "respond"]] = Field(
        default_factory=lambda: ["approve", "edit", "reject", "respond"]
    )
    description: str | None = Field(default=None, max_length=2_000)


class ResponseFormatDefinition(BaseModel):
    registry_name: str | None = Field(default=None, min_length=1)
    json_schema: dict[str, Any] | None = None

    @model_validator(mode="after")
    def exactly_one_source(self) -> ResponseFormatDefinition:
        values = [self.registry_name is not None, self.json_schema is not None]
        if sum(values) != 1:
            raise ValueError(
                "response_format requires exactly one of registry_name or json_schema"
            )
        return self


class BackendKind(StrEnum):
    STATE = "state"
    FILESYSTEM = "filesystem"
    LOCAL_SHELL = "local_shell"
    STORE = "store"
    COMPOSITE = "composite"
    REGISTRY = "registry"


class BackendDefinition(BaseModel):
    kind: BackendKind = BackendKind.STATE
    root_dir: str | None = None
    virtual_mode: bool = True
    env: dict[str, str] = Field(default_factory=dict)
    env_from_secrets: dict[str, str] = Field(default_factory=dict)
    namespace: list[str] = Field(default_factory=lambda: ["filesystem"])
    namespace_context_keys: list[str] = Field(default_factory=list)
    registry_name: str | None = None
    default: BackendDefinition | None = None
    routes: dict[str, BackendDefinition] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_backend_config(self) -> BackendDefinition:
        if self.kind in {BackendKind.FILESYSTEM, BackendKind.LOCAL_SHELL} and not self.root_dir:
            raise ValueError(f"backend kind {self.kind.value!r} requires root_dir")
        if self.kind == BackendKind.REGISTRY and not self.registry_name:
            raise ValueError("backend kind 'registry' requires registry_name")
        if self.kind == BackendKind.COMPOSITE and self.default is None:
            raise ValueError("backend kind 'composite' requires default")
        if self.kind != BackendKind.COMPOSITE and self.routes:
            raise ValueError("backend routes are only valid for composite backends")
        return self


class SeedFileDefinition(BaseModel):
    virtual_path: str = Field(min_length=1)
    source_path: str = Field(min_length=1)


class SubagentDefinition(BaseModel):
    name: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    description: str = Field(min_length=1, max_length=2_000)
    system_prompt: str = Field(min_length=1, max_length=100_000)
    tool_names: list[str] = Field(default_factory=list)
    mcp: MCPDefinition = Field(default_factory=MCPDefinition)
    model: ModelDefinition | None = None
    middleware: list[NamedComponentDefinition] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    permissions: list[FilesystemPermissionDefinition] = Field(default_factory=list)
    interrupt_on: dict[str, bool | InterruptRuleDefinition] = Field(default_factory=dict)
    response_format: ResponseFormatDefinition | None = None


class AgentDefinition(BaseModel):
    agent_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    version: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2_000)
    system_prompt: str = Field(min_length=1, max_length=100_000)
    model: ModelDefinition

    tool_names: list[str] = Field(default_factory=list)
    mcp: MCPDefinition = Field(default_factory=MCPDefinition)
    middleware: list[NamedComponentDefinition] = Field(default_factory=list)
    subagents: list[SubagentDefinition] = Field(default_factory=list)
    registered_subagent_names: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    memory: list[str] = Field(default_factory=list)
    permissions: list[FilesystemPermissionDefinition] = Field(default_factory=list)
    backend: BackendDefinition = Field(default_factory=BackendDefinition)
    interrupt_on: dict[str, bool | InterruptRuleDefinition] = Field(default_factory=dict)
    response_format: ResponseFormatDefinition | None = None
    state_schema_name: str | None = None
    context_schema_name: str | None = None
    checkpointer_name: str | None = None
    store_name: str | None = None
    debug: bool = False
    graph_name: str | None = None
    cache_name: str | None = None
    seed_files: list[SeedFileDefinition] = Field(default_factory=list)

    enabled: bool = True
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_definition(self) -> AgentDefinition:
        names = [subagent.name for subagent in self.subagents]
        if len(names) != len(set(names)):
            raise ValueError("Subagent names must be unique within an agent definition")

        registered_names = self.registered_subagent_names
        if len(registered_names) != len(set(registered_names)):
            raise ValueError("registered_subagent_names values must be unique")

        virtual_paths = [item.virtual_path for item in self.seed_files]
        if len(virtual_paths) != len(set(virtual_paths)):
            raise ValueError("seed_files virtual_path values must be unique")
        return self


class FileAgentDefinitionRepository:
    """Versioned agent definitions loaded from immutable JSON files."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._definitions: dict[tuple[str, int], AgentDefinition] = {}
        self._paths: dict[tuple[str, int], Path] = {}

    async def load(
        self,
        validator: Callable[[list[AgentDefinition]], None] | None = None,
    ) -> None:
        if not self._directory.exists():
            raise RuntimeError(
                f"Agent definitions directory not found: {self._directory}"
            )

        definitions: dict[tuple[str, int], AgentDefinition] = {}
        paths: dict[tuple[str, int], Path] = {}
        for path in sorted(self._directory.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            definition = AgentDefinition.model_validate(data)
            key = (definition.agent_id, definition.version)
            if key in definitions:
                raise RuntimeError(f"Duplicate agent definition: {key}")
            definitions[key] = definition
            paths[key] = path

        if not definitions:
            raise RuntimeError(f"No agent definitions found in {self._directory}")
        enabled = [item for item in definitions.values() if item.enabled]
        if validator is not None:
            validator(enabled)
        self._definitions = definitions
        self._paths = paths

    async def get(
        self,
        agent_id: str,
        version: int | None = None,
    ) -> AgentDefinition:
        candidates = [
            definition
            for (stored_id, _), definition in self._definitions.items()
            if stored_id == agent_id and definition.enabled
        ]
        if not candidates:
            raise AgentDefinitionNotFoundError(
                f"Agent {agent_id!r} does not exist or is disabled"
            )

        if version is None:
            return max(candidates, key=lambda item: item.version)

        definition = self._definitions.get((agent_id, version))
        if definition is None or not definition.enabled:
            raise AgentDefinitionNotFoundError(
                f"Agent {agent_id!r} version {version} does not exist or is disabled"
            )
        return definition

    async def list_enabled(self) -> list[AgentDefinition]:
        return sorted(
            (item for item in self._definitions.values() if item.enabled),
            key=lambda item: (item.agent_id, item.version),
        )

    async def list_all(self) -> list[AgentDefinition]:
        """Return every loaded definition, including disabled versions."""

        return sorted(
            self._definitions.values(),
            key=lambda item: (item.agent_id, item.version),
        )

    def definition_path(self, agent_id: str, version: int) -> Path:
        """Return the canonical on-disk path for a definition version."""

        return self._paths.get(
            (agent_id, version),
            self._directory / f"{agent_id}-v{version}.json",
        )

    def contains(self, agent_id: str, version: int) -> bool:
        return (agent_id, version) in self._definitions

    @property
    def directory(self) -> Path:
        return self._directory
