from __future__ import annotations

import asyncio
import inspect
import os
from dataclasses import dataclass, field
from typing import Any

from deepagents import FilesystemPermission, create_deep_agent
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver

from agent_platform.application.agents.backends import BackendFactory
from agent_platform.application.agents.components import (
    CacheRegistry,
    CheckpointerRegistry,
    ContextSchemaRegistry,
    ModelRegistry,
    ResponseFormatRegistry,
    StateSchemaRegistry,
    StoreRegistry,
    SubagentRegistry,
)
from agent_platform.application.agents.custom_models import ChatOllamaNativeReasoning
from agent_platform.application.agents.definitions import (
    AgentDefinition,
    FileAgentDefinitionRepository,
    FilesystemPermissionDefinition,
    ModelAdapter,
    ModelDefinition,
    ResponseFormatDefinition,
    SubagentDefinition,
)
from agent_platform.application.agents.mcp import MCPToolProvider
from agent_platform.application.agents.middleware import MiddlewareRegistry
from agent_platform.application.agents.runtime_types import ResolvedAgent
from agent_platform.application.agents.tools import ToolRegistry


@dataclass(frozen=True, slots=True)
class AgentCacheKey:
    agent_id: str
    version: int


@dataclass(slots=True)
class CompiledAgentBundle:
    graph: Any
    resources: list[Any] = field(default_factory=list)


class SecretResolver:
    def resolve(self, secret_name: str) -> str:
        value = os.getenv(secret_name)
        if not value:
            raise RuntimeError(f"Secret {secret_name!r} is not configured")
        return value


class DynamicAgentFactory:
    """Compiles immutable JSON definitions into Deep Agent graphs.

    JSON can only reference allowlisted server-side components. It cannot import
    arbitrary Python modules or execute code supplied by an API caller.
    """

    def __init__(
        self,
        *,
        default_checkpointer: BaseCheckpointSaver,
        checkpointers: CheckpointerRegistry,
        tool_registry: ToolRegistry,
        middleware_registry: MiddlewareRegistry,
        mcp_tool_provider: MCPToolProvider,
        backend_factory: BackendFactory,
        models: ModelRegistry,
        response_formats: ResponseFormatRegistry,
        state_schemas: StateSchemaRegistry,
        context_schemas: ContextSchemaRegistry,
        stores: StoreRegistry,
        caches: CacheRegistry,
        subagents: SubagentRegistry,
        secret_resolver: SecretResolver,
    ) -> None:
        self._default_checkpointer = default_checkpointer
        self._checkpointers = checkpointers
        self._tool_registry = tool_registry
        self._middleware_registry = middleware_registry
        self._mcp_tool_provider = mcp_tool_provider
        self._backend_factory = backend_factory
        self._models = models
        self._response_formats = response_formats
        self._state_schemas = state_schemas
        self._context_schemas = context_schemas
        self._stores = stores
        self._caches = caches
        self._subagents = subagents
        self._secret_resolver = secret_resolver

    async def create(self, definition: AgentDefinition) -> CompiledAgentBundle:
        model = self._create_model(definition.model)
        main_mcp = await self._mcp_tool_provider.resolve(definition.mcp)
        inline_subagents, subagent_resources = await self._create_inline_subagents(
            definition.subagents
        )
        registered_subagents = [
            self._subagents.resolve(name) for name in definition.registered_subagent_names
        ]
        tool_names = list(definition.tool_names)
        if "emit_a2ui" in tool_names and "request_user_input" not in tool_names:
            tool_names.append("request_user_input")
        tools = [
            *self._tool_registry.resolve_many(tool_names),
            *main_mcp.tools,
        ]
        self._validate_unique_tools(tools, owner=definition.agent_id)

        middleware = self._middleware_registry.resolve_many(definition.middleware)
        permissions = self._create_permissions(definition.permissions)
        interrupt_on = self._create_interrupt_on(definition.interrupt_on)
        response_format = self._resolve_response_format(definition.response_format)
        state_schema = self._state_schemas.resolve(definition.state_schema_name)
        context_schema = self._context_schemas.resolve(definition.context_schema_name)
        checkpointer = (
            self._checkpointers.resolve(definition.checkpointer_name)
            if definition.checkpointer_name is not None
            else self._default_checkpointer
        )
        backend = self._backend_factory.create(definition.backend)
        store = self._stores.resolve(definition.store_name)
        cache = self._caches.resolve(definition.cache_name)

        system_prompt = definition.system_prompt
        if "emit_a2ui" in definition.tool_names:
            system_prompt = (
                f"{system_prompt}\n\nUI execution rule: When the user asks for a UI, form, "
                "or interactive component, "
                "use reasonable defaults and call emit_a2ui in the current turn before answering. "
                "Do not ask about optional framework or styling choices unless UI generation "
                "is impossible. "
                "Only ask a clarifying question when a required fact is genuinely missing. "
                "When you are uncertain about a required choice, do not ask a plain-text question: "
                "call request_user_input with an A2UI clarification form using Select "
                "(radio-style choices), Checkbox, or Input plus a Button action. "
                "This tool pauses the graph until submission; "
                "treat its returned data model as the user's answer and continue in the same run."
            )

        graph = create_deep_agent(
            name=definition.graph_name or definition.agent_id,
            model=model,
            system_prompt=system_prompt,
            tools=tools,
            middleware=middleware,
            subagents=[*inline_subagents, *registered_subagents] or None,
            skills=list(definition.skills) or None,
            memory=list(definition.memory) or None,
            permissions=permissions or None,
            backend=backend,
            interrupt_on=interrupt_on or None,
            response_format=response_format,
            state_schema=state_schema,
            context_schema=context_schema,
            checkpointer=checkpointer,
            store=store,
            debug=definition.debug,
            cache=cache,
        )
        resources: list[Any] = [*subagent_resources]
        if main_mcp.client is not None:
            resources.append(main_mcp.client)
        return CompiledAgentBundle(graph=graph, resources=resources)

    async def _create_inline_subagents(
        self,
        definitions: list[SubagentDefinition],
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        subagents: list[dict[str, Any]] = []
        resources: list[Any] = []
        for definition in definitions:
            mcp = await self._mcp_tool_provider.resolve(definition.mcp)
            tool_names = list(definition.tool_names)
            if "emit_a2ui" in tool_names and "request_user_input" not in tool_names:
                tool_names.append("request_user_input")
            tools = [
                *self._tool_registry.resolve_many(tool_names),
                *mcp.tools,
            ]
            self._validate_unique_tools(tools, owner=f"subagent:{definition.name}")

            result: dict[str, Any] = {
                "name": definition.name,
                "description": definition.description,
                "system_prompt": definition.system_prompt,
            }
            if tools:
                result["tools"] = tools
            if definition.model is not None:
                result["model"] = self._create_model(definition.model)
            middleware = self._middleware_registry.resolve_many(definition.middleware)
            if middleware:
                result["middleware"] = middleware
            if definition.skills:
                result["skills"] = list(definition.skills)
            permissions = self._create_permissions(definition.permissions)
            if permissions:
                result["permissions"] = permissions
            interrupt_on = self._create_interrupt_on(definition.interrupt_on)
            if interrupt_on:
                result["interrupt_on"] = interrupt_on
            response_format = self._resolve_response_format(definition.response_format)
            if response_format is not None:
                result["response_format"] = response_format
            subagents.append(result)
            if mcp.client is not None:
                resources.append(mcp.client)
        return subagents, resources

    def _create_model(self, definition: ModelDefinition) -> Any:
        if definition.registry_name is not None:
            return self._models.resolve(definition.registry_name)
        if definition.model_name is None:
            raise RuntimeError("Direct model configuration requires model_name")

        if definition.adapter == ModelAdapter.OLLAMA_NATIVE:
            headers = dict(definition.headers)
            for header_name, secret_name in definition.headers_from_secrets.items():
                headers[header_name] = self._secret_resolver.resolve(secret_name)
            if definition.api_key_secret is not None:
                headers[definition.api_key_header] = (
                    definition.api_key_prefix
                    + self._secret_resolver.resolve(definition.api_key_secret)
                )
            return ChatOllamaNativeReasoning(
                model=definition.model_name,
                base_url=str(definition.base_url).rstrip("/"),
                api_path=definition.api_path,
                temperature=definition.temperature if definition.temperature is not None else 0.7,
                timeout=definition.timeout_seconds,
                enable_thinking=definition.enable_thinking,
                max_retries=definition.max_retries,
                headers=headers or None,
                request_options=dict(definition.extra),
            )

        if definition.api_key_secret is None:
            raise RuntimeError("OpenAI-compatible model requires api_key_secret")
        model_kwargs: dict[str, Any] = {
            "model": definition.model_name,
            "api_key": self._secret_resolver.resolve(definition.api_key_secret),
            "timeout": definition.timeout_seconds,
            "max_retries": definition.max_retries,
            "streaming": True,
            # Standardized content blocks expose provider-supported reasoning.
            "output_version": "v1",
            **definition.extra,
        }
        default_headers = dict(definition.headers)
        for header_name, secret_name in definition.headers_from_secrets.items():
            default_headers[header_name] = self._secret_resolver.resolve(secret_name)
        if default_headers:
            model_kwargs["default_headers"] = default_headers
        if definition.base_url is not None:
            model_kwargs["base_url"] = str(definition.base_url).rstrip("/")
        if definition.temperature is not None:
            model_kwargs["temperature"] = definition.temperature
        return ChatOpenAI(**model_kwargs)

    @staticmethod
    def _create_permissions(
        definitions: list[FilesystemPermissionDefinition],
    ) -> list[FilesystemPermission]:
        return [
            FilesystemPermission(
                operations=list(definition.operations),
                paths=list(definition.paths),
                mode=definition.mode,
            )
            for definition in definitions
        ]

    @staticmethod
    def _create_interrupt_on(values: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for tool_name, value in values.items():
            if isinstance(value, bool):
                result[tool_name] = value
            else:
                result[tool_name] = value.model_dump(exclude_none=True)
        return result

    def _resolve_response_format(
        self,
        definition: ResponseFormatDefinition | None,
    ) -> Any | None:
        if definition is None:
            return None
        if definition.registry_name is not None:
            return self._response_formats.resolve(definition.registry_name)
        return definition.json_schema

    @staticmethod
    def _validate_unique_tools(tools: list[Any], *, owner: str) -> None:
        names: list[str] = []
        for tool in tools:
            name = getattr(tool, "name", None) or getattr(tool, "__name__", None)
            if not name and isinstance(tool, dict):
                name = str(tool.get("name", ""))
            if not name:
                raise RuntimeError(f"Agent component {owner!r} contains an unnamed tool")
            names.append(str(name))
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise RuntimeError(
                f"Agent component {owner!r} contains duplicate tool names: " + ", ".join(duplicates)
            )


class AgentProvider:
    def __init__(
        self,
        *,
        repository: FileAgentDefinitionRepository,
        factory: DynamicAgentFactory,
    ) -> None:
        self._repository = repository
        self._factory = factory
        self._cache: dict[AgentCacheKey, CompiledAgentBundle] = {}
        self._locks: dict[AgentCacheKey, asyncio.Lock] = {}
        self._registry_lock = asyncio.Lock()

    async def get(
        self,
        agent_id: str,
        version: int | None = None,
    ) -> ResolvedAgent:
        definition = await self._repository.get(agent_id, version)
        key = AgentCacheKey(definition.agent_id, definition.version)
        cached = self._cache.get(key)
        if cached is not None:
            return ResolvedAgent(cached.graph, definition)

        lock = await self._get_lock(key)
        async with lock:
            cached = self._cache.get(key)
            if cached is None:
                cached = await self._factory.create(definition)
                self._cache[key] = cached
            return ResolvedAgent(cached.graph, definition)

    async def invalidate(
        self,
        agent_id: str,
        version: int | None = None,
    ) -> None:
        keys = [
            key
            for key in self._cache
            if key.agent_id == agent_id and (version is None or key.version == version)
        ]
        for key in keys:
            bundle = self._cache.pop(key, None)
            if bundle is not None:
                await self._close_bundle(bundle)

    async def invalidate_all(self) -> None:
        bundles = list(self._cache.values())
        self._cache.clear()
        for bundle in bundles:
            await self._close_bundle(bundle)

    async def _get_lock(self, key: AgentCacheKey) -> asyncio.Lock:
        async with self._registry_lock:
            return self._locks.setdefault(key, asyncio.Lock())

    @staticmethod
    async def _close_bundle(bundle: CompiledAgentBundle) -> None:
        for resource in reversed(bundle.resources):
            closer = getattr(resource, "aclose", None)
            if closer is not None:
                result = closer()
                if inspect.isawaitable(result):
                    await result
                continue
            closer = getattr(resource, "close", None)
            if closer is not None:
                result = closer()
                if inspect.isawaitable(result):
                    await result
