from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent_platform.application.agents.definitions import AgentDefinition

ToolCallable = Callable[..., Any]


class ToolRegistry:
    """Server-side allowlist of executable agent tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolCallable] = {}

    def register(self, name: str, tool: ToolCallable) -> None:
        normalized = name.strip()
        if not normalized:
            raise ValueError("Tool name must not be empty")
        if normalized in self._tools:
            raise ValueError(f"Tool {normalized!r} is already registered")
        self._tools[normalized] = tool

    def resolve_many(self, names: list[str]) -> list[ToolCallable]:
        result: list[ToolCallable] = []
        for name in names:
            tool = self._tools.get(name)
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
        return sorted(self._tools)
