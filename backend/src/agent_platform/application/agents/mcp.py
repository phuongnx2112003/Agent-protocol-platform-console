from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from langchain_mcp_adapters.client import MultiServerMCPClient
from pydantic import BaseModel, Field, HttpUrl, model_validator

from agent_platform.application.agents.definitions import MCPDefinition


class SecretHeaderDefinition(BaseModel):
    secret_name: str = Field(min_length=1)
    prefix: str = ""


class MCPServerDefinition(BaseModel):
    name: str = Field(min_length=1, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
    transport: Literal["http", "streamable_http", "sse", "stdio"]
    enabled: bool = True
    url: HttpUrl | None = None
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    cwd: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    env_from_secrets: dict[str, str] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    headers_from_secrets: dict[str, SecretHeaderDefinition] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_transport(self) -> MCPServerDefinition:
        if self.transport == "stdio" and not self.command:
            raise ValueError("stdio MCP server requires command")
        if self.transport != "stdio" and self.url is None:
            raise ValueError(f"{self.transport} MCP server requires url")
        return self


class MCPServerFile(BaseModel):
    servers: list[MCPServerDefinition] = Field(default_factory=list)


class MCPServerRegistry:
    def __init__(self, config_path: Path, *, filesystem_enabled: bool = False) -> None:
        self._config_path = config_path
        self._filesystem_enabled = filesystem_enabled
        self._servers: dict[str, MCPServerDefinition] = {}

    async def load(self) -> None:
        if not self._config_path.exists():
            self._servers = {}
            return
        payload = MCPServerFile.model_validate_json(self._config_path.read_text(encoding="utf-8"))
        servers: dict[str, MCPServerDefinition] = {}
        for server in payload.servers:
            if server.name in servers:
                raise RuntimeError(f"Duplicate MCP server definition: {server.name}")
            if server.name == "local-filesystem" and not self._filesystem_enabled:
                server = server.model_copy(update={"enabled": False})
            servers[server.name] = server
        self._servers = servers

    def validate_references(self, names: list[str]) -> None:
        missing = [name for name in names if name not in self._servers]
        disabled = [
            name for name in names if name in self._servers and not self._servers[name].enabled
        ]
        if missing:
            raise RuntimeError(f"Unknown MCP servers: {', '.join(sorted(missing))}")
        if disabled:
            raise RuntimeError(f"Disabled MCP servers: {', '.join(sorted(disabled))}")

    def list_names(self) -> list[str]:
        return sorted(name for name, item in self._servers.items() if item.enabled)

    def list_all(self) -> list[MCPServerDefinition]:
        return sorted(self._servers.values(), key=lambda item: item.name)

    @property
    def config_path(self) -> Path:
        return self._config_path

    def resolve_connections(self, names: list[str]) -> dict[str, dict[str, Any]]:
        self.validate_references(names)
        return {name: self._to_connection(self._servers[name]) for name in names}

    @staticmethod
    def _required_secret(name: str) -> str:
        value = os.getenv(name)
        if not value:
            raise RuntimeError(f"Secret {name!r} is not configured")
        return value

    def _to_connection(self, server: MCPServerDefinition) -> dict[str, Any]:
        if server.transport == "stdio":
            env = dict(server.env)
            for env_name, secret_name in server.env_from_secrets.items():
                env[env_name] = self._required_secret(secret_name)
            connection: dict[str, Any] = {
                "transport": "stdio",
                "command": server.command,
                "args": list(server.args),
                "env": env,
            }
            if server.cwd:
                connection["cwd"] = server.cwd
            return connection

        headers = dict(server.headers)
        for header_name, secret in server.headers_from_secrets.items():
            headers[header_name] = secret.prefix + self._required_secret(secret.secret_name)
        return {
            "transport": server.transport,
            "url": str(server.url),
            "headers": headers,
        }


@dataclass(slots=True)
class ResolvedMCPTools:
    tools: list[Any]
    client: MultiServerMCPClient | None = None


class MCPToolProvider:
    def __init__(self, registry: MCPServerRegistry) -> None:
        self._registry = registry

    async def resolve(self, definition: MCPDefinition) -> ResolvedMCPTools:
        if not definition.server_names:
            return ResolvedMCPTools(tools=[])

        from langchain_mcp_adapters.client import MultiServerMCPClient

        connections = self._registry.resolve_connections(definition.server_names)
        client = MultiServerMCPClient(
            connections,
            handle_tool_errors=definition.handle_tool_errors,
            tool_name_prefix=definition.tool_name_prefix,
        )
        tools = list(await client.get_tools())

        if definition.tool_allowlist:
            allowed = set(definition.tool_allowlist)
            tools = [tool for tool in tools if getattr(tool, "name", "") in allowed]
            loaded = {getattr(tool, "name", "") for tool in tools}
            missing = allowed - loaded
            if missing:
                raise RuntimeError(
                    "Configured MCP tools were not exposed by selected servers: "
                    + ", ".join(sorted(missing))
                )

        denied = set(definition.tool_denylist)
        if denied:
            tools = [tool for tool in tools if getattr(tool, "name", "") not in denied]
        return ResolvedMCPTools(tools=tools, client=client)
