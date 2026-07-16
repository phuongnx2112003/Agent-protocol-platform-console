from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_platform.application.agents.tool_catalog import (
    ManagedToolCatalogService,
    ManagedToolWrite,
)
from agent_platform.application.agents.tools import ToolRegistry
from agent_platform.core.errors import ResourceNotFoundError


class _MissingRecordSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, *_args):
        return None


def _missing_record_session():
    return _MissingRecordSession()


def test_managed_tool_requires_safe_absolute_url() -> None:
    with pytest.raises(ValidationError, match="absolute HTTP or HTTPS"):
        ManagedToolWrite(
            name="lookup",
            display_name="Lookup",
            description="Looks up a record from the company API.",
            url="file:///etc/passwd",
        )


def test_managed_tool_schema_must_be_an_object() -> None:
    with pytest.raises(ValidationError, match="JSON Schema object"):
        ManagedToolWrite(
            name="lookup",
            display_name="Lookup",
            description="Looks up a record from the company API.",
            url="https://example.com/lookup",
            input_schema={"type": "array"},
        )


def test_python_tool_requires_run_function() -> None:
    with pytest.raises(ValidationError, match=r"run\(arguments\)"):
        ManagedToolWrite(
            name="calculator",
            display_name="Calculator",
            description="Calculates a value from the supplied arguments.",
            tool_type="python",
            code="value = 42",
        )


def test_python_tool_does_not_require_http_url() -> None:
    tool = ManagedToolWrite(
        name="calculator",
        display_name="Calculator",
        description="Calculates a value from the supplied arguments.",
        tool_type="python",
        code="def run(arguments):\n    return arguments\n",
    )

    assert tool.url is None


def test_tool_registry_keeps_native_tools_when_managed_tools_refresh() -> None:
    registry = ToolRegistry()

    def native() -> str:
        return "native"

    def first() -> str:
        return "first"

    def second() -> str:
        return "second"

    registry.register("native", native)
    registry.replace_managed({"first": first})
    registry.replace_managed({"second": second})

    assert registry.list_names() == ["native", "second"]
    assert registry.resolve_many(["native", "second"]) == [native, second]


def test_managed_tool_cannot_shadow_native_tool() -> None:
    registry = ToolRegistry()
    registry.register("native", lambda: "native")

    with pytest.raises(ValueError, match="conflict"):
        registry.replace_managed({"native": lambda: "managed"})


@pytest.mark.asyncio
async def test_updating_missing_managed_tool_does_not_create_it() -> None:
    catalog = ManagedToolCatalogService(
        sessions=_missing_record_session,
        registry=ToolRegistry(),
        encryption_secret="test-secret",
        runner_socket="/tmp/not-used.sock",
    )
    payload = ManagedToolWrite(
        name="lookup",
        display_name="Lookup",
        description="Looks up a record from the company API.",
        url="https://example.com/lookup",
    )

    with pytest.raises(ResourceNotFoundError, match="does not exist"):
        await catalog.save_tool("missing-id", payload)
