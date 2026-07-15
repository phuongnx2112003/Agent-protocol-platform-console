from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="agent-protocol-platform", alias="APP_NAME")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT", ge=1, le=65535)
    public_base_url: str = Field(default="http://localhost:8000", alias="PUBLIC_BASE_URL")
    cors_origins: list[str] = Field(default_factory=list, alias="CORS_ORIGINS")

    admin_api_key: str | None = Field(default=None, alias="ADMIN_API_KEY")

    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    postgres_url: str = Field(
        default="postgresql://agent:agent@localhost:5432/agent",
        alias="POSTGRES_URL",
    )

    agent_definitions_dir: Path = Field(
        default=Path("configs/agents"), alias="AGENT_DEFINITIONS_DIR"
    )
    a2a_remotes_file: Path = Field(
        default=Path("configs/a2a-remotes.json"), alias="A2A_REMOTES_FILE"
    )
    mcp_servers_file: Path = Field(
        default=Path("configs/mcp-servers.json"), alias="MCP_SERVERS_FILE"
    )
    agent_assets_root: Path = Field(
        default=Path("."), alias="AGENT_ASSETS_ROOT"
    )
    default_agent_id: str = Field(default="default", alias="DEFAULT_AGENT_ID")

    default_llm_model: str = Field(default="gpt-4.1-mini", alias="DEFAULT_LLM_MODEL")
    default_llm_base_url: str | None = Field(
        default="https://api.openai.com/v1", alias="DEFAULT_LLM_BASE_URL"
    )
    default_llm_api_key_secret: str = Field(
        default="OPENAI_API_KEY", alias="DEFAULT_LLM_API_KEY_SECRET"
    )

    a2a_enabled: bool = Field(default=True, alias="A2A_ENABLED")
    a2a_mount_path: str = Field(default="/a2a", alias="A2A_MOUNT_PATH")
    a2a_public_url: str = Field(default="http://localhost:8000/a2a", alias="A2A_PUBLIC_URL")
    a2a_agent_name: str = Field(default="Agent Protocol Platform", alias="A2A_AGENT_NAME")
    a2a_agent_description: str = Field(
        default="Dynamic Deep Agent exposed through A2A", alias="A2A_AGENT_DESCRIPTION"
    )

    a2a_task_timeout_seconds: float = Field(
        default=900.0,
        alias="A2A_TASK_TIMEOUT_SECONDS",
        gt=0,
        le=86_400,
    )
    a2a_task_store_backend: str = Field(
        default="postgres", alias="A2A_TASK_STORE_BACKEND", pattern="^(postgres|memory)$"
    )
    allow_in_memory_a2a_task_store: bool = Field(
        default=False, alias="ALLOW_IN_MEMORY_A2A_TASK_STORE"
    )
    a2a_database_url: str | None = Field(default=None, alias="A2A_DATABASE_URL")
    a2a_task_table_name: str = Field(
        default="a2a_tasks", alias="A2A_TASK_TABLE_NAME", pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$"
    )
    a2a_task_create_table: bool = Field(default=True, alias="A2A_TASK_CREATE_TABLE")
    a2a_database_pool_size: int = Field(
        default=5, alias="A2A_DATABASE_POOL_SIZE", ge=1, le=100
    )
    a2a_database_max_overflow: int = Field(
        default=10, alias="A2A_DATABASE_MAX_OVERFLOW", ge=0, le=200
    )

    ag_ui_enabled: bool = Field(default=True, alias="AG_UI_ENABLED")
    a2ui_enabled: bool = Field(default=True, alias="A2UI_ENABLED")

    worker_heartbeat_seconds: float = Field(
        default=5.0, alias="WORKER_HEARTBEAT_SECONDS", gt=0, le=60
    )
    worker_ttl_seconds: int = Field(default=20, alias="WORKER_TTL_SECONDS", ge=5, le=300)
    thread_start_lock_seconds: int = Field(
        default=30, alias="THREAD_START_LOCK_SECONDS", ge=5, le=300
    )
    event_stream_max_length: int = Field(
        default=10_000, alias="EVENT_STREAM_MAX_LENGTH", ge=100, le=1_000_000
    )
    command_block_ms: int = Field(default=5_000, alias="COMMAND_BLOCK_MS", ge=100, le=60_000)

    @model_validator(mode="after")
    def validate_durable_a2a_store(self) -> Settings:
        if (
            self.a2a_task_store_backend == "memory"
            and not self.allow_in_memory_a2a_task_store
        ):
            raise ValueError(
                "In-memory A2A task storage is disabled. Set "
                "ALLOW_IN_MEMORY_A2A_TASK_STORE=true only for disposable local tests."
            )
        return self

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
