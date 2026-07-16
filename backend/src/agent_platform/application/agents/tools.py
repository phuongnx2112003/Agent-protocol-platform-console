from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_platform.application.agents.definitions import AgentDefinition

ToolCallable = Callable[..., Any]


class ToolRegistry:
    """Server-side allowlist of executable agent tools."""

    def __init__(self) -> None:
        self._native_tools: dict[str, ToolCallable] = {}
        self._managed_tools: dict[str, ToolCallable] = {}

    def register(self, name: str, tool: ToolCallable) -> None:
        normalized = name.strip()
        if not normalized:
            raise ValueError("Tool name must not be empty")
        if normalized in self._native_tools or normalized in self._managed_tools:
            raise ValueError(f"Tool {normalized!r} is already registered")
        self._native_tools[normalized] = tool

    def replace_managed(self, tools: dict[str, ToolCallable]) -> None:
        collisions = sorted(set(tools) & set(self._native_tools))
        if collisions:
            raise ValueError("Managed tools conflict with native tools: " + ", ".join(collisions))
        self._managed_tools = dict(tools)

    def native_names(self) -> set[str]:
        return set(self._native_tools)

    def resolve_many(self, names: list[str]) -> list[ToolCallable]:
        result: list[ToolCallable] = []
        for name in names:
            tool = self._managed_tools.get(name) or self._native_tools.get(name)
            if tool is None:
                raise KeyError(f"Tool {name!r} is not registered")
            result.append(tool)
        return result

    def validate_definitions(self, definitions: list[AgentDefinition]) -> None:
        for definition in definitions:
            referenced = [
                *definition.tool_names,
                *(
                    tool_name
                    for subagent in definition.subagents
                    for tool_name in subagent.tool_names
                ),
            ]
            try:
                self.resolve_many(referenced)
            except KeyError as exc:
                raise RuntimeError(
                    f"Agent {definition.agent_id!r} v{definition.version} references "
                    f"an unavailable tool: {exc}"
                ) from exc

    def list_names(self) -> list[str]:
        return sorted({*self._native_tools, *self._managed_tools})
