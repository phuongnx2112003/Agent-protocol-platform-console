import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_platform.application.agents.definitions import (
    AgentDefinition,
    FileAgentDefinitionRepository,
)
from agent_platform.core.errors import AgentDefinitionNotFoundError


def _definition(version: int, *, enabled: bool = True) -> dict[str, object]:
    return {
        "agent_id": "demo",
        "version": version,
        "name": f"Demo v{version}",
        "system_prompt": "Act as a demo agent.",
        "model": {
            "model_name": "test-model",
            "api_key_secret": "TEST_API_KEY",
        },
        "subagents": [
            {
                "name": "reviewer",
                "description": "Reviews the result",
                "system_prompt": "Review the result and report defects.",
            }
        ],
        "enabled": enabled,
    }


@pytest.mark.asyncio
async def test_repository_returns_latest_enabled_version(tmp_path: Path) -> None:
    (tmp_path / "demo-v1.json").write_text(
        json.dumps(_definition(1)),
        encoding="utf-8",
    )
    (tmp_path / "demo-v2.json").write_text(
        json.dumps(_definition(2)),
        encoding="utf-8",
    )
    repository = FileAgentDefinitionRepository(tmp_path)
    await repository.load()

    latest = await repository.get("demo")
    assert latest.version == 2
    assert latest.subagents[0].name == "reviewer"


@pytest.mark.asyncio
async def test_disabled_agent_is_not_resolved(tmp_path: Path) -> None:
    (tmp_path / "demo-v1.json").write_text(
        json.dumps(_definition(1, enabled=False)),
        encoding="utf-8",
    )
    repository = FileAgentDefinitionRepository(tmp_path)
    await repository.load()

    with pytest.raises(AgentDefinitionNotFoundError):
        await repository.get("demo")


def test_subagent_tools_default_to_empty() -> None:
    definition = AgentDefinition.model_validate(_definition(1))
    assert definition.subagents[0].tool_names == []


def test_duplicate_subagent_names_are_rejected() -> None:
    value = _definition(1)
    value["subagents"] = [
        {
            "name": "reviewer",
            "description": "First reviewer",
            "system_prompt": "Review once.",
        },
        {
            "name": "reviewer",
            "description": "Second reviewer",
            "system_prompt": "Review twice.",
        },
    ]
    with pytest.raises(ValidationError):
        AgentDefinition.model_validate(value)


def test_full_deep_agent_configuration_fields_are_parsed() -> None:
    value = _definition(1)
    value.update(
        {
            "registered_subagent_names": ["reviewer-v2"],
            "skills": ["/resources/skills/"],
            "memory": ["/resources/memory/AGENTS.md"],
            "state_schema_name": "platform_state",
            "context_schema_name": "default_context",
            "checkpointer_name": "postgres",
            "store_name": "memory",
            "cache_name": "memory",
            "debug": True,
            "graph_name": "demo-graph",
        }
    )
    definition = AgentDefinition.model_validate(value)

    assert definition.state_schema_name == "platform_state"
    assert definition.checkpointer_name == "postgres"
    assert definition.registered_subagent_names == ["reviewer-v2"]
    assert definition.skills == ["/resources/skills/"]
    assert definition.memory == ["/resources/memory/AGENTS.md"]
    assert definition.debug is True


def test_registered_model_configuration_is_supported() -> None:
    value = _definition(1)
    value["model"] = {"registry_name": "enterprise-model"}

    definition = AgentDefinition.model_validate(value)

    assert definition.model.registry_name == "enterprise-model"
    assert definition.model.model_name is None


def test_model_source_must_be_unambiguous() -> None:
    value = _definition(1)
    value["model"] = {
        "registry_name": "enterprise-model",
        "model_name": "gpt-example",
        "api_key_secret": "TEST_API_KEY",
    }

    with pytest.raises(ValidationError):
        AgentDefinition.model_validate(value)


def test_ollama_native_model_can_enable_reasoning_without_api_key() -> None:
    value = _definition(1)
    value["model"] = {
        "adapter": "ollama_native",
        "model_name": "qwen3:8b",
        "base_url": "http://localhost:11434",
        "enable_thinking": True,
    }

    definition = AgentDefinition.model_validate(value)

    assert definition.model.adapter.value == "ollama_native"
    assert definition.model.enable_thinking is True
    assert definition.model.api_key_secret is None
