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
    environment: str = Field(
        default="development", alias="ENVIRONMENT", pattern="^(development|staging|production)$"
    )
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT", ge=1, le=65535)
    worker_mode: str = Field(
        default="embedded", alias="WORKER_MODE", pattern="^(embedded|external)$"
    )
    runtime_role: str = Field(default="api", alias="RUNTIME_ROLE", pattern="^(api|worker)$")
    public_base_url: str = Field(default="http://localhost:8000", alias="PUBLIC_BASE_URL")
    cors_origins: list[str] = Field(default_factory=list, alias="CORS_ORIGINS")

    # Authentication and authorization
    auth_mode: str = Field(default="local", alias="AUTH_MODE", pattern="^(local|oidc|hybrid)$")
    jwt_secret_key: str = Field(
        default="change-this-development-secret-with-at-least-32-characters",
        alias="JWT_SECRET_KEY",
        min_length=32,
    )
    data_encryption_key: str | None = Field(default=None, alias="DATA_ENCRYPTION_KEY")
    python_tool_runner_socket: str = "/var/run/agent-tools/runner.sock"
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_issuer: str = Field(default="agent-protocol-platform", alias="JWT_ISSUER")
    jwt_audience: str = Field(default="agent-platform-console", alias="JWT_AUDIENCE")
    access_token_expire_minutes: int = Field(
        default=30, alias="ACCESS_TOKEN_EXPIRE_MINUTES", ge=5, le=1440
    )
    refresh_token_expire_days: int = Field(
        default=7, alias="REFRESH_TOKEN_EXPIRE_DAYS", ge=1, le=90
    )
    refresh_cookie_name: str = Field(default="agent_platform_refresh", alias="REFRESH_COOKIE_NAME")
    refresh_cookie_secure: bool = Field(default=False, alias="REFRESH_COOKIE_SECURE")
    refresh_cookie_samesite: str = Field(
        default="lax", alias="REFRESH_COOKIE_SAMESITE", pattern="^(lax|strict|none)$"
    )
    bootstrap_admin_username: str | None = Field(default=None, alias="BOOTSTRAP_ADMIN_USERNAME")
    bootstrap_admin_password: str | None = Field(default=None, alias="BOOTSTRAP_ADMIN_PASSWORD")
    bootstrap_admin_email: str | None = Field(default=None, alias="BOOTSTRAP_ADMIN_EMAIL")
    bootstrap_admin_display_name: str = Field(
        default="Platform Administrator", alias="BOOTSTRAP_ADMIN_DISPLAY_NAME"
    )
    login_rate_limit_attempts: int = Field(
        default=10, alias="LOGIN_RATE_LIMIT_ATTEMPTS", ge=3, le=100
    )
    login_rate_limit_window_seconds: int = Field(
        default=300, alias="LOGIN_RATE_LIMIT_WINDOW_SECONDS", ge=30, le=86_400
    )

    oidc_issuer: str | None = Field(default=None, alias="OIDC_ISSUER")
    oidc_audience: str | None = Field(default=None, alias="OIDC_AUDIENCE")
    oidc_jwks_url: str | None = Field(default=None, alias="OIDC_JWKS_URL")
    oidc_algorithms: list[str] = Field(default_factory=lambda: ["RS256"], alias="OIDC_ALGORITHMS")
    oidc_username_claim: str = Field(default="preferred_username", alias="OIDC_USERNAME_CLAIM")
    oidc_display_name_claim: str = Field(default="name", alias="OIDC_DISPLAY_NAME_CLAIM")
    oidc_role_claim: str = Field(default="roles", alias="OIDC_ROLE_CLAIM")
    oidc_role_mapping: dict[str, str] = Field(
        default_factory=lambda: {
            "agent-viewer": "viewer",
            "agent-editor": "editor",
            "agent-admin": "admin",
        },
        alias="OIDC_ROLE_MAPPING",
    )

    allow_legacy_admin_key: bool = Field(default=False, alias="ALLOW_LEGACY_ADMIN_KEY")
    admin_api_key: str | None = Field(default=None, alias="ADMIN_API_KEY")

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    json_logging: bool = Field(default=True, alias="JSON_LOGGING")
    metrics_enabled: bool = Field(default=True, alias="METRICS_ENABLED")
    metrics_bearer_token: str | None = Field(
        default=None, alias="METRICS_BEARER_TOKEN", min_length=24
    )

    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    postgres_url: str = Field(
        default="postgresql://agent:agent@localhost:5432/agent",
        alias="POSTGRES_URL",
    )
    security_auto_create_tables: bool = Field(default=False, alias="SECURITY_AUTO_CREATE_TABLES")

    agent_definitions_dir: Path = Field(
        default=Path("configs/agents"), alias="AGENT_DEFINITIONS_DIR"
    )
    a2a_remotes_file: Path = Field(
        default=Path("configs/a2a-remotes.json"), alias="A2A_REMOTES_FILE"
    )
    mcp_servers_file: Path = Field(
        default=Path("configs/mcp-servers.json"), alias="MCP_SERVERS_FILE"
    )
    mcp_filesystem_enabled: bool = Field(default=False, alias="MCP_FILESYSTEM_ENABLED")
    agent_assets_root: Path = Field(default=Path("."), alias="AGENT_ASSETS_ROOT")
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

    a2a_auth_mode: str = Field(default="none", alias="A2A_AUTH_MODE", pattern="^(none|bearer)$")
    a2a_bearer_tokens: list[str] = Field(default_factory=list, alias="A2A_BEARER_TOKENS")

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
    a2a_database_pool_size: int = Field(default=5, alias="A2A_DATABASE_POOL_SIZE", ge=1, le=100)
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
        if self.a2a_task_store_backend == "memory" and not self.allow_in_memory_a2a_task_store:
            raise ValueError(
                "In-memory A2A task storage is disabled. Set "
                "ALLOW_IN_MEMORY_A2A_TASK_STORE=true only for disposable local tests."
            )
        return self

    @field_validator("metrics_bearer_token", mode="before")
    @classmethod
    def parse_optional_metrics_token(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("cors_origins", "oidc_algorithms", "a2a_bearer_tokens", mode="before")
    @classmethod
    def parse_csv_lists(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("oidc_role_mapping", mode="before")
    @classmethod
    def parse_role_mapping(cls, value: object) -> object:
        if isinstance(value, str):
            import json

            return json.loads(value)
        return value

    @model_validator(mode="after")
    def validate_auth_configuration(self) -> Settings:
        if self.auth_mode in {"oidc", "hybrid"}:
            missing = [
                name
                for name, value in {
                    "OIDC_ISSUER": self.oidc_issuer,
                    "OIDC_AUDIENCE": self.oidc_audience,
                    "OIDC_JWKS_URL": self.oidc_jwks_url,
                }.items()
                if not value
            ]
            if missing:
                raise ValueError("OIDC authentication requires: " + ", ".join(missing))
        if self.a2a_auth_mode == "bearer" and not self.a2a_bearer_tokens:
            raise ValueError("A2A_AUTH_MODE=bearer requires A2A_BEARER_TOKENS")
        if self.allow_legacy_admin_key and not self.admin_api_key:
            raise ValueError("ALLOW_LEGACY_ADMIN_KEY=true requires ADMIN_API_KEY")
        if self.environment == "production":
            unsafe_defaults = []
            if self.jwt_secret_key == "change-this-development-secret-with-at-least-32-characters":
                unsafe_defaults.append("JWT_SECRET_KEY")
            if not self.data_encryption_key or len(self.data_encryption_key) < 32:
                unsafe_defaults.append("DATA_ENCRYPTION_KEY")
            if not self.refresh_cookie_secure:
                unsafe_defaults.append("REFRESH_COOKIE_SECURE=true")
            if self.a2a_enabled and self.a2a_auth_mode == "none":
                unsafe_defaults.append("A2A_AUTH_MODE=bearer")
            if "localhost" in self.public_base_url or self.public_base_url.startswith("http://"):
                unsafe_defaults.append("PUBLIC_BASE_URL=https://...")
            if unsafe_defaults:
                raise ValueError(
                    "Production configuration is unsafe; configure: "
                    + ", ".join(unsafe_defaults)
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
