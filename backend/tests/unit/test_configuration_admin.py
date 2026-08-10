from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_platform.application.agents.admin import ConfigurationAdminService
from agent_platform.application.agents.definitions import (
    AgentDefinition,
    FileAgentDefinitionRepository,
)
from agent_platform.application.agents.mcp import MCPServerRegistry
from agent_platform.core.errors import ResourceConflictError
from agent_platform.protocols.a2a.remotes import A2ARemoteRegistry


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def set(
        self,
        key: str,
        value: str,
        *,
        nx: bool = False,
        ex: int | None = None,
    ) -> bool:
        del ex
        if nx and key in self.values:
            return False
        self.values[key] = value
        return True

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def incr(self, key: str) -> int:
        value = int(self.values.get(key, "0")) + 1
        self.values[key] = str(value)
        return value

    async def eval(self, script: str, number_of_keys: int, key: str, token: str) -> int:
        del script, number_of_keys
        if self.values.get(key) == token:
            del self.values[key]
            return 1
        return 0


class FakeValidator:
    def validate(self, definitions: list[AgentDefinition]) -> None:
        if not definitions:
            raise RuntimeError("definitions required")


class FakeProvider:
    def __init__(self) -> None:
        self.invalidations = 0

    async def invalidate_all(self) -> None:
        self.invalidations += 1


def make_definition(version: int, *, enabled: bool = True) -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            "agent_id": "default",
            "version": version,
            "name": f"Default v{version}",
            "description": "test",
            "system_prompt": "You are a test agent.",
            "model": {
                "model_name": "test-model",
                "base_url": "http://localhost:8000/v1",
                "api_key_secret": "TEST_KEY",
            },
            "enabled": enabled,
        }
    )


async def create_service(
    tmp_path: Path,
) -> tuple[
    ConfigurationAdminService,
    FileAgentDefinitionRepository,
    FakeProvider,
]:
    definitions_dir = tmp_path / "agents"
    definitions_dir.mkdir()
    (definitions_dir / "default-v1.json").write_text(
        json.dumps(make_definition(1).model_dump(mode="json")),
        encoding="utf-8",
    )
    mcp_path = tmp_path / "mcp.json"
    mcp_path.write_text('{"servers": []}', encoding="utf-8")
    a2a_path = tmp_path / "a2a.json"
    a2a_path.write_text('{"agents": []}', encoding="utf-8")

    repository = FileAgentDefinitionRepository(definitions_dir)
    validator = FakeValidator()
    await repository.load(validator=validator.validate)
    mcp = MCPServerRegistry(mcp_path)
    await mcp.load()
    a2a = A2ARemoteRegistry(a2a_path)
    await a2a.load()
    provider = FakeProvider()
    service = ConfigurationAdminService(
        redis=FakeRedis(),  # type: ignore[arg-type]
        definitions=repository,
        validator=validator,  # type: ignore[arg-type]
        provider=provider,  # type: ignore[arg-type]
        mcp_registry=mcp,
        a2a_remotes=a2a,
    )
    return service, repository, provider


@pytest.mark.asyncio
async def test_save_agent_version_atomically(tmp_path: Path) -> None:
    service, repository, provider = await create_service(tmp_path)

    path = await service.save_agent(make_definition(2), overwrite=False)

    assert path.name == "default-v2.json"
    assert path.exists()
    assert [(item.agent_id, item.version) for item in await repository.list_all()] == [
        ("default", 1),
        ("default", 2),
    ]
    assert provider.invalidations == 1
    assert await service.current_revision() == 1


@pytest.mark.asyncio
async def test_save_existing_agent_requires_overwrite(tmp_path: Path) -> None:
    service, _, _ = await create_service(tmp_path)

    with pytest.raises(ResourceConflictError):
        await service.save_agent(make_definition(1), overwrite=False)


@pytest.mark.asyncio
async def test_delete_agent_keeps_other_version(tmp_path: Path) -> None:
    service, repository, _ = await create_service(tmp_path)
    await service.save_agent(make_definition(2), overwrite=False)

    await service.delete_agent("default", 1)

    assert [(item.agent_id, item.version) for item in await repository.list_all()] == [
        ("default", 2)
    ]


def test_ensure_unique_is_linear_and_reports_duplicates() -> None:
    values = [f"item-{index}" for index in range(10_000)] + ["item-42"]
    with pytest.raises(ValueError, match="item-42"):
        ConfigurationAdminService._ensure_unique(values, "test")
