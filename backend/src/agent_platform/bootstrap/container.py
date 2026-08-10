from __future__ import annotations

from dataclasses import dataclass

from redis.asyncio import Redis

from agent_platform.application.agents.admin import ConfigurationAdminService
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
from agent_platform.application.agents.definitions import FileAgentDefinitionRepository
from agent_platform.application.agents.mcp import MCPServerRegistry
from agent_platform.application.agents.middleware import MiddlewareRegistry
from agent_platform.application.agents.model_catalog import ModelCatalogService
from agent_platform.application.agents.provider import AgentProvider
from agent_platform.application.agents.tool_catalog import ManagedToolCatalogService
from agent_platform.application.agents.tools import ToolRegistry
from agent_platform.application.agents.validation import AgentDefinitionValidator
from agent_platform.application.conversation.coordinator import ConversationCoordinator
from agent_platform.application.conversation.interrupt_store import InterruptStore
from agent_platform.application.conversation.message_store import ConversationMessageStore
from agent_platform.application.conversation.run_store import AgentRunStore
from agent_platform.application.conversation.thread_access import ThreadAccessService
from agent_platform.core.config import Settings
from agent_platform.infrastructure.redis.event_store import RedisEventStore
from agent_platform.infrastructure.redis.run_repository import RedisRunRepository
from agent_platform.protocols.a2a.client import A2AClientService
from agent_platform.protocols.a2a.remotes import A2ARemoteRegistry
from agent_platform.protocols.a2ui.catalog import A2UICatalogRegistry
from agent_platform.protocols.a2ui.service import A2UIService
from agent_platform.runtime.worker import WorkerRuntime
from agent_platform.security.audit import AuditService
from agent_platform.security.database import SecurityDatabase
from agent_platform.security.oidc import OIDCVerifier
from agent_platform.security.rate_limit import LoginRateLimiter
from agent_platform.security.service import IdentityService
from agent_platform.security.tokens import TokenService


@dataclass(slots=True)
class ApplicationContainer:
    settings: Settings
    redis: Redis
    repository: RedisRunRepository
    event_store: RedisEventStore
    agent_definitions: FileAgentDefinitionRepository
    agent_provider: AgentProvider
    tool_registry: ToolRegistry
    tool_catalog: ManagedToolCatalogService
    middleware_registry: MiddlewareRegistry
    mcp_registry: MCPServerRegistry
    model_registry: ModelRegistry
    model_catalog: ModelCatalogService
    response_formats: ResponseFormatRegistry
    state_schemas: StateSchemaRegistry
    context_schemas: ContextSchemaRegistry
    checkpointer_registry: CheckpointerRegistry
    registered_subagents: SubagentRegistry
    store_registry: StoreRegistry
    cache_registry: CacheRegistry
    backend_registry: BackendRegistry
    definition_validator: AgentDefinitionValidator
    config_admin: ConfigurationAdminService
    coordinator: ConversationCoordinator
    thread_access: ThreadAccessService
    message_store: ConversationMessageStore
    run_store: AgentRunStore
    interrupt_store: InterruptStore
    worker: WorkerRuntime
    a2ui_service: A2UIService
    a2ui_catalogs: A2UICatalogRegistry
    a2a_remotes: A2ARemoteRegistry
    a2a_client: A2AClientService
    audit_service: AuditService
    security_database: SecurityDatabase
    identity_service: IdentityService
    token_service: TokenService
    login_rate_limiter: LoginRateLimiter
    oidc_verifier: OIDCVerifier | None
