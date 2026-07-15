from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_platform.application.agents.components import (
    BackendRegistry,
    CacheRegistry,
    CheckpointerRegistry,
    ContextSchemaRegistry,
    ModelRegistry,
    ResponseFormatRegistry,
    StateSchemaRegistry,
    StoreRegistry,
    SubagentRegistry,
)
from agent_platform.application.agents.definitions import (
    AgentDefinition,
    BackendDefinition,
    BackendKind,
    NamedComponentDefinition,
    ResponseFormatDefinition,
)
from agent_platform.application.agents.mcp import MCPServerRegistry
from agent_platform.application.agents.middleware import MiddlewareRegistry
from agent_platform.application.agents.tools import ToolRegistry


class AgentDefinitionValidator:
    """Fails fast for unsafe or unresolved dynamic agent definitions."""

    def __init__(
        self,
        *,
        tool_registry: ToolRegistry,
        middleware_registry: MiddlewareRegistry,
        mcp_registry: MCPServerRegistry,
        models: ModelRegistry,
        response_formats: ResponseFormatRegistry,
        state_schemas: StateSchemaRegistry,
        context_schemas: ContextSchemaRegistry,
        checkpointers: CheckpointerRegistry,
        stores: StoreRegistry,
        caches: CacheRegistry,
        backends: BackendRegistry,
        subagents: SubagentRegistry,
        seed_files_root: Path,
    ) -> None:
        self._tool_registry = tool_registry
        self._middleware_registry = middleware_registry
        self._mcp_registry = mcp_registry
        self._models = models
        self._response_formats = response_formats
        self._state_schemas = state_schemas
        self._context_schemas = context_schemas
        self._checkpointers = checkpointers
        self._stores = stores
        self._caches = caches
        self._backends = backends
        self._subagents = subagents
        self._seed_files_root = seed_files_root.resolve()

    def validate(self, definitions: list[AgentDefinition]) -> None:
        self._tool_registry.validate_definitions(definitions)
        for definition in definitions:
            self._validate_one(definition)

    def _validate_one(self, definition: AgentDefinition) -> None:
        self._validate_model(definition.agent_id, definition.model)
        self._validate_named_middleware(definition.agent_id, definition.middleware)
        self._mcp_registry.validate_references(definition.mcp.server_names)
        self._validate_backend(definition.backend)
        self._validate_local_paths(definition.agent_id, definition.skills, "skill")
        self._validate_local_paths(definition.agent_id, definition.memory, "memory")

        missing_registered_subagents = [
            name
            for name in definition.registered_subagent_names
            if not self._subagents.contains(name)
        ]
        if missing_registered_subagents:
            raise RuntimeError(
                f"Agent {definition.agent_id!r} references unavailable registered "
                "subagents: " + ", ".join(sorted(missing_registered_subagents))
            )

        for subagent in definition.subagents:
            owner = f"{definition.agent_id}/{subagent.name}"
            if subagent.model is not None:
                self._validate_model(owner, subagent.model)
            self._validate_named_middleware(owner, subagent.middleware)
            self._mcp_registry.validate_references(subagent.mcp.server_names)
            self._validate_response_format(owner, subagent.response_format)
            self._validate_local_paths(owner, subagent.skills, "skill")

        self._validate_response_format(definition.agent_id, definition.response_format)
        self._validate_registry_reference(
            owner=definition.agent_id,
            component_type="state schema",
            value=definition.state_schema_name,
            registry=self._state_schemas,
        )
        self._validate_registry_reference(
            owner=definition.agent_id,
            component_type="context schema",
            value=definition.context_schema_name,
            registry=self._context_schemas,
        )
        self._validate_registry_reference(
            owner=definition.agent_id,
            component_type="checkpointer",
            value=definition.checkpointer_name,
            registry=self._checkpointers,
        )
        self._validate_registry_reference(
            owner=definition.agent_id,
            component_type="store",
            value=definition.store_name,
            registry=self._stores,
        )
        self._validate_registry_reference(
            owner=definition.agent_id,
            component_type="cache",
            value=definition.cache_name,
            registry=self._caches,
        )

        for seed in definition.seed_files:
            source = self._safe_asset_path(seed.source_path, definition.agent_id)
            if not source.is_file():
                raise RuntimeError(
                    f"Agent {definition.agent_id!r} seed file does not exist: {source}"
                )


    def _validate_model(self, owner: str, definition: Any) -> None:
        if definition.registry_name is not None and not self._models.contains(
            definition.registry_name
        ):
            raise RuntimeError(
                f"Agent component {owner!r} references unavailable model "
                f"{definition.registry_name!r}"
            )

    def _validate_named_middleware(
        self,
        owner: str,
        definitions: list[NamedComponentDefinition],
    ) -> None:
        missing = [
            item.name
            for item in definitions
            if not self._middleware_registry.contains(item.name)
        ]
        if missing:
            raise RuntimeError(
                f"Agent component {owner!r} references unavailable middleware: "
                + ", ".join(sorted(missing))
            )

    def _validate_response_format(
        self,
        owner: str,
        response: ResponseFormatDefinition | None,
    ) -> None:
        if (
            response
            and response.registry_name
            and not self._response_formats.contains(response.registry_name)
        ):
            raise RuntimeError(
                f"Agent component {owner!r} references unavailable response format "
                f"{response.registry_name!r}"
            )

    @staticmethod
    def _validate_registry_reference(
        *,
        owner: str,
        component_type: str,
        value: str | None,
        registry: Any,
    ) -> None:
        if not registry.contains(value):
            raise RuntimeError(
                f"Agent {owner!r} references unavailable {component_type} {value!r}"
            )

    def _validate_backend(self, definition: BackendDefinition) -> None:
        if definition.kind == BackendKind.REGISTRY and not self._backends.contains(
            definition.registry_name
        ):
            raise RuntimeError(
                f"Unavailable registered backend: {definition.registry_name!r}"
            )
        if definition.kind == BackendKind.COMPOSITE:
            if definition.default is not None:
                self._validate_backend(definition.default)
            for route in definition.routes.values():
                self._validate_backend(route)

    def _validate_local_paths(
        self,
        owner: str,
        values: list[str],
        resource_type: str,
    ) -> None:
        for value in values:
            path = self._safe_asset_path(value.lstrip("/"), owner)
            if not path.exists():
                raise RuntimeError(
                    f"Agent component {owner!r} {resource_type} path does not exist: "
                    f"{path}"
                )

    def _safe_asset_path(self, value: str, owner: str) -> Path:
        candidate = Path(value)
        path = (
            candidate.resolve()
            if candidate.is_absolute()
            else (self._seed_files_root / candidate).resolve()
        )
        try:
            path.relative_to(self._seed_files_root)
        except ValueError as exc:
            raise RuntimeError(
                f"Agent component {owner!r} resource escapes configured root: {value}"
            ) from exc
        return path
