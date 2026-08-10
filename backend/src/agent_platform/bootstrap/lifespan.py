from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI
from langgraph.cache.memory import InMemoryCache
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres import AsyncPostgresStore
from redis.asyncio import Redis

from agent_platform.application.agents.admin import ConfigurationAdminService
from agent_platform.application.agents.backends import BackendFactory
from agent_platform.application.agents.components import (
    BackendRegistry,
    CacheRegistry,
    CheckpointerRegistry,
    ContextSchemaRegistry,
    DefaultAgentContext,
    ModelRegistry,
    ResponseFormatRegistry,
    StateSchemaRegistry,
    StoreRegistry,
    SubagentRegistry,
    TechnicalAnswer,
)
from agent_platform.application.agents.definitions import FileAgentDefinitionRepository
from agent_platform.application.agents.mcp import MCPServerRegistry, MCPToolProvider
from agent_platform.application.agents.middleware import (
    MiddlewareRegistry,
    create_human_in_the_loop_middleware,
    create_model_call_limit_middleware,
    create_model_retry_middleware,
    create_pii_middleware,
    create_todo_list_middleware,
    create_tool_audit_middleware,
    create_tool_call_limit_middleware,
    create_tool_retry_middleware,
)
from agent_platform.application.agents.model_catalog import ModelCatalogService
from agent_platform.application.agents.provider import (
    AgentProvider,
    DynamicAgentFactory,
    SecretResolver,
)
from agent_platform.application.agents.state_schemas import PlatformAgentState
from agent_platform.application.agents.tool_catalog import ManagedToolCatalogService
from agent_platform.application.agents.tools import ToolRegistry
from agent_platform.application.agents.validation import AgentDefinitionValidator
from agent_platform.application.conversation.coordinator import ConversationCoordinator
from agent_platform.application.conversation.failed_turn_store import FailedTurnStore
from agent_platform.application.conversation.interrupt_store import InterruptStore
from agent_platform.application.conversation.message_store import ConversationMessageStore
from agent_platform.application.conversation.outbox_dispatcher import ConversationOutboxDispatcher
from agent_platform.application.conversation.policy import MessagePolicyResolver
from agent_platform.application.conversation.run_store import AgentRunStore
from agent_platform.application.conversation.thread_access import ThreadAccessService
from agent_platform.bootstrap.container import ApplicationContainer
from agent_platform.core.config import get_settings
from agent_platform.infrastructure.redis.event_store import RedisEventStore
from agent_platform.infrastructure.redis.keys import (
    CHECKPOINTER_READY_KEY,
    CHECKPOINTER_SETUP_LOCK_KEY,
    POSTGRES_STORE_READY_KEY,
    POSTGRES_STORE_SETUP_LOCK_KEY,
)
from agent_platform.infrastructure.redis.run_repository import RedisRunRepository
from agent_platform.protocols.a2a.client import A2AClientService
from agent_platform.protocols.a2a.remotes import A2ARemoteRegistry
from agent_platform.protocols.a2a.tool import create_delegate_to_a2a_tool
from agent_platform.protocols.a2ui.catalog import A2UICatalogRegistry
from agent_platform.protocols.a2ui.service import A2UIService
from agent_platform.protocols.a2ui.tool import (
    create_emit_a2ui_tool,
    create_request_user_input_tool,
)
from agent_platform.runtime.worker import WorkerRuntime
from agent_platform.security.audit import AuditService
from agent_platform.security.database import SecurityDatabase
from agent_platform.security.oidc import OIDCVerifier
from agent_platform.security.passwords import PasswordService
from agent_platform.security.rate_limit import LoginRateLimiter
from agent_platform.security.service import IdentityService
from agent_platform.security.tokens import TokenService


async def _setup_checkpointer_once(*, redis: Redis, checkpointer: AsyncPostgresSaver) -> None:
    if await redis.get(CHECKPOINTER_READY_KEY) == "1":
        return
    token = uuid4().hex
    acquired = bool(await redis.set(CHECKPOINTER_SETUP_LOCK_KEY, token, nx=True, ex=60))
    if acquired:
        try:
            await checkpointer.setup()
            await redis.set(CHECKPOINTER_READY_KEY, "1")
            return
        finally:
            if await redis.get(CHECKPOINTER_SETUP_LOCK_KEY) == token:
                await redis.delete(CHECKPOINTER_SETUP_LOCK_KEY)

    for _ in range(300):
        if await redis.get(CHECKPOINTER_READY_KEY) == "1":
            return
        await asyncio.sleep(0.1)
    raise RuntimeError("Timed out waiting for PostgreSQL checkpointer setup")


async def _setup_postgres_store_once(*, redis: Redis, store: AsyncPostgresStore) -> None:
    if await redis.get(POSTGRES_STORE_READY_KEY) == "1":
        return
    token = uuid4().hex
    acquired = bool(await redis.set(POSTGRES_STORE_SETUP_LOCK_KEY, token, nx=True, ex=60))
    if acquired:
        try:
            await store.setup()
            await redis.set(POSTGRES_STORE_READY_KEY, "1")
            return
        finally:
            if await redis.get(POSTGRES_STORE_SETUP_LOCK_KEY) == token:
                await redis.delete(POSTGRES_STORE_SETUP_LOCK_KEY)

    for _ in range(300):
        if await redis.get(POSTGRES_STORE_READY_KEY) == "1":
            return
        await asyncio.sleep(0.1)
    raise RuntimeError("Timed out waiting for PostgreSQL store setup")


@asynccontextmanager
async def application_lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # redis-py 8 defaults socket_timeout to 5 seconds. That is too short for
    # the worker's configurable XREAD and the 15-second event-stream XREAD.
    redis_socket_timeout = max(20.0, settings.command_block_ms / 1_000 + 5.0)
    redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=5.0,
        socket_timeout=redis_socket_timeout,
    )
    await redis.ping()
    checkpointer_context = AsyncPostgresSaver.from_conn_string(settings.postgres_url)
    checkpointer = await checkpointer_context.__aenter__()
    store_context = AsyncPostgresStore.from_conn_string(settings.postgres_url)
    postgres_store = await store_context.__aenter__()
    security_database = SecurityDatabase(settings.postgres_url)

    try:
        await _setup_checkpointer_once(redis=redis, checkpointer=checkpointer)
        await _setup_postgres_store_once(redis=redis, store=postgres_store)
        if settings.security_auto_create_tables:
            await security_database.setup()
        else:
            await security_database.ping()

        audit_service = AuditService(security_database.sessions)
        token_service = TokenService(
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            access_minutes=settings.access_token_expire_minutes,
            refresh_days=settings.refresh_token_expire_days,
        )
        identity_service = IdentityService(
            sessions=security_database.sessions,
            passwords=PasswordService(),
            tokens=token_service,
            audit=audit_service,
        )
        login_rate_limiter = LoginRateLimiter(
            redis=redis,
            attempts=settings.login_rate_limit_attempts,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        await identity_service.ensure_system_roles()
        # A worker does not serve identities.  Keeping bootstrap work in the API
        # role prevents two separately deployed processes from racing to create
        # the initial administrator at startup.
        if settings.runtime_role != "worker":
            await identity_service.bootstrap_admin(
                username=settings.bootstrap_admin_username,
                password=settings.bootstrap_admin_password,
                email=settings.bootstrap_admin_email,
                display_name=settings.bootstrap_admin_display_name,
            )
        oidc_verifier = None
        if settings.auth_mode in {"oidc", "hybrid"}:
            oidc_verifier = OIDCVerifier(
                jwks_url=settings.oidc_jwks_url or "",
                issuer=settings.oidc_issuer or "",
                audience=settings.oidc_audience or "",
                algorithms=settings.oidc_algorithms,
                username_claim=settings.oidc_username_claim,
                display_name_claim=settings.oidc_display_name_claim,
                role_claim=settings.oidc_role_claim,
                role_mapping={key: value for key, value in settings.oidc_role_mapping.items()},
                role_resolver=identity_service.permissions_for_role,
            )

        a2a_resources = getattr(app.state, "a2a_resources", None)
        if a2a_resources is not None:
            initializer = getattr(a2a_resources.task_store, "initialize", None)
            if initializer is not None:
                await initializer()

        repository = RedisRunRepository(redis)
        event_store = RedisEventStore(redis, max_length=settings.event_stream_max_length)
        a2ui_catalogs = A2UICatalogRegistry()
        a2ui_service = A2UIService(
            redis=redis,
            event_store=event_store,
            catalogs=a2ui_catalogs,
        )

        a2a_remotes = A2ARemoteRegistry(settings.a2a_remotes_file)
        await a2a_remotes.load()
        a2a_client = A2AClientService(a2a_remotes)

        tool_registry = ToolRegistry()
        if settings.a2ui_enabled:
            tool_registry.register("emit_a2ui", create_emit_a2ui_tool(a2ui_service))
            tool_registry.register(
                "request_user_input", create_request_user_input_tool(a2ui_service)
            )
        if settings.a2a_enabled:
            tool_registry.register(
                "delegate_to_remote_agent",
                create_delegate_to_a2a_tool(a2a_client),
            )
        tool_catalog = ManagedToolCatalogService(
            sessions=security_database.sessions,
            registry=tool_registry,
            encryption_secret=settings.data_encryption_key or settings.jwt_secret_key,
            runner_socket=settings.python_tool_runner_socket,
        )
        await tool_catalog.refresh_registry()

        middleware_registry = MiddlewareRegistry()
        middleware_registry.register("tool_audit", create_tool_audit_middleware)
        middleware_registry.register("tool_retry", create_tool_retry_middleware)
        middleware_registry.register("model_call_limit", create_model_call_limit_middleware)
        middleware_registry.register("tool_call_limit", create_tool_call_limit_middleware)
        middleware_registry.register("model_retry", create_model_retry_middleware)
        middleware_registry.register("todo_list", create_todo_list_middleware)
        middleware_registry.register("pii", create_pii_middleware)
        middleware_registry.register("human_in_the_loop", create_human_in_the_loop_middleware)

        mcp_registry = MCPServerRegistry(
            settings.mcp_servers_file,
            filesystem_enabled=settings.mcp_filesystem_enabled,
        )
        await mcp_registry.load()
        mcp_tool_provider = MCPToolProvider(mcp_registry)

        models = ModelRegistry()
        model_catalog = ModelCatalogService(
            sessions=security_database.sessions,
            registry=models,
            encryption_secret=settings.data_encryption_key or settings.jwt_secret_key,
        )
        await model_catalog.refresh_registry()

        response_formats = ResponseFormatRegistry()
        response_formats.register("technical_answer", TechnicalAnswer)

        state_schemas = StateSchemaRegistry()
        state_schemas.register("platform_state", PlatformAgentState)

        context_schemas = ContextSchemaRegistry()
        context_schemas.register("default_context", DefaultAgentContext)

        checkpointers = CheckpointerRegistry()
        checkpointers.register("postgres", checkpointer)

        registered_subagents = SubagentRegistry()
        registered_subagents.register(
            "read_only_reviewer",
            {
                "name": "read-only-reviewer",
                "description": "Reviews delegated work without write permissions.",
                "system_prompt": (
                    "Review the delegated result for correctness, security, "
                    "reliability and maintainability."
                ),
                "tools": [],
            },
        )

        stores = StoreRegistry()
        stores.register("postgres", postgres_store)

        caches = CacheRegistry()
        caches.register("memory", InMemoryCache())

        backends = BackendRegistry()
        secret_resolver = SecretResolver()
        backend_factory = BackendFactory(
            registry=backends,
            secret_resolver=secret_resolver,
        )

        validator = AgentDefinitionValidator(
            tool_registry=tool_registry,
            middleware_registry=middleware_registry,
            mcp_registry=mcp_registry,
            models=models,
            response_formats=response_formats,
            state_schemas=state_schemas,
            context_schemas=context_schemas,
            checkpointers=checkpointers,
            stores=stores,
            caches=caches,
            backends=backends,
            subagents=registered_subagents,
            seed_files_root=settings.agent_assets_root,
        )
        definitions = FileAgentDefinitionRepository(settings.agent_definitions_dir)
        await definitions.load(validator=validator.validate)

        factory = DynamicAgentFactory(
            default_checkpointer=checkpointer,
            checkpointers=checkpointers,
            tool_registry=tool_registry,
            middleware_registry=middleware_registry,
            mcp_tool_provider=mcp_tool_provider,
            backend_factory=backend_factory,
            models=models,
            response_formats=response_formats,
            state_schemas=state_schemas,
            context_schemas=context_schemas,
            stores=stores,
            caches=caches,
            subagents=registered_subagents,
            secret_resolver=secret_resolver,
        )
        agent_provider = AgentProvider(repository=definitions, factory=factory)
        config_admin = ConfigurationAdminService(
            redis=redis,
            definitions=definitions,
            validator=validator,
            provider=agent_provider,
            mcp_registry=mcp_registry,
            a2a_remotes=a2a_remotes,
            audit=audit_service,
        )
        thread_access = ThreadAccessService(security_database.sessions)
        message_store = ConversationMessageStore(security_database.sessions)
        run_store = AgentRunStore(security_database.sessions)
        interrupt_store = InterruptStore(security_database.sessions)
        failed_turn_store = FailedTurnStore(security_database.sessions)
        worker = WorkerRuntime(
            agent_provider=agent_provider,
            repository=repository,
            event_store=event_store,
            settings=settings,
            run_store=run_store,
            interrupt_store=interrupt_store,
            failed_turn_store=failed_turn_store,
        )
        coordinator = ConversationCoordinator(
            repository=repository,
            event_store=event_store,
            worker=worker,
            agent_provider=agent_provider,
            policy=MessagePolicyResolver(),
            settings=settings,
            failed_turn_store=failed_turn_store,
        )
        container = ApplicationContainer(
            settings=settings,
            redis=redis,
            repository=repository,
            event_store=event_store,
            agent_definitions=definitions,
            agent_provider=agent_provider,
            tool_registry=tool_registry,
            tool_catalog=tool_catalog,
            middleware_registry=middleware_registry,
            mcp_registry=mcp_registry,
            model_registry=models,
            model_catalog=model_catalog,
            response_formats=response_formats,
            state_schemas=state_schemas,
            context_schemas=context_schemas,
            checkpointer_registry=checkpointers,
            registered_subagents=registered_subagents,
            store_registry=stores,
            cache_registry=caches,
            backend_registry=backends,
            definition_validator=validator,
            config_admin=config_admin,
            coordinator=coordinator,
            thread_access=thread_access,
            message_store=message_store,
            run_store=run_store,
            interrupt_store=interrupt_store,
            worker=worker,
            a2ui_service=a2ui_service,
            a2ui_catalogs=a2ui_catalogs,
            a2a_remotes=a2a_remotes,
            a2a_client=a2a_client,
            audit_service=audit_service,
            security_database=security_database,
            identity_service=identity_service,
            token_service=token_service,
            login_rate_limiter=login_rate_limiter,
            oidc_verifier=oidc_verifier,
        )
        if settings.worker_mode == "embedded" or settings.runtime_role == "worker":
            await worker.start()
        app.state.container = container

        async def watch_configuration_revision() -> None:
            revision = await config_admin.current_revision()
            while True:
                await asyncio.sleep(2)
                revision = await config_admin.reload_if_revision_changed(revision)

        config_watch_task = asyncio.create_task(
            watch_configuration_revision(),
            name="agent-config-revision-watcher",
        )
        outbox_stopping = asyncio.Event()
        outbox_task = None
        if settings.runtime_role != "worker":
            outbox_dispatcher = ConversationOutboxDispatcher(
                message_store=message_store,
                coordinator=coordinator,
                event_store=event_store,
            )
            outbox_task = asyncio.create_task(
                outbox_dispatcher.run(outbox_stopping),
                name="conversation-outbox-dispatcher",
            )
        try:
            yield
        finally:
            config_watch_task.cancel()
            outbox_stopping.set()
            if outbox_task is not None:
                outbox_task.cancel()
            await asyncio.gather(
                config_watch_task,
                *([outbox_task] if outbox_task is not None else []),
                return_exceptions=True,
            )
    finally:
        container = getattr(app.state, "container", None)
        if container is not None:
            if (
                container.settings.worker_mode == "embedded"
                or container.settings.runtime_role == "worker"
            ):
                await container.worker.stop()
        a2a_resources = getattr(app.state, "a2a_resources", None)
        if a2a_resources is not None and a2a_resources.database_engine is not None:
            await a2a_resources.database_engine.dispose()
        await security_database.close()
        await store_context.__aexit__(None, None, None)
        await checkpointer_context.__aexit__(None, None, None)
        await redis.aclose()
