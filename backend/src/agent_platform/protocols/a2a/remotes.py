from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field, HttpUrl


class RemoteAgentDefinition(BaseModel):
    remote_agent_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    base_url: HttpUrl
    enabled: bool = True
    description: str = ""


class RemoteAgentFile(BaseModel):
    agents: list[RemoteAgentDefinition] = Field(default_factory=list)


class A2ARemoteRegistry:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._agents: dict[str, RemoteAgentDefinition] = {}

    async def load(self) -> None:
        if not self._path.exists():
            self._agents = {}
            return
        value = RemoteAgentFile.model_validate_json(self._path.read_text(encoding="utf-8"))
        self._agents = {item.remote_agent_id: item for item in value.agents}

    def get(self, remote_agent_id: str) -> RemoteAgentDefinition:
        agent = self._agents.get(remote_agent_id)
        if agent is None or not agent.enabled:
            raise KeyError(f"Remote A2A agent {remote_agent_id!r} is not allowlisted")
        return agent

    def list(self) -> list[RemoteAgentDefinition]:
        return sorted(
            (item for item in self._agents.values() if item.enabled),
            key=lambda item: item.remote_agent_id,
        )

    def list_all(self) -> list[RemoteAgentDefinition]:
        return sorted(self._agents.values(), key=lambda item: item.remote_agent_id)

    @property
    def config_path(self) -> Path:
        return self._path
