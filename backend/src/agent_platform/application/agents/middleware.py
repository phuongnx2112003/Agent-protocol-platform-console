from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    PIIMiddleware,
    TodoListMiddleware,
    ToolCallLimitMiddleware,
    ToolRetryMiddleware,
    wrap_tool_call,
)

from agent_platform.application.agents.definitions import NamedComponentDefinition

logger = logging.getLogger(__name__)
MiddlewareFactory = Callable[[dict[str, Any]], Any]


class MiddlewareRegistry:
    """Allowlisted middleware factories addressable from agent JSON definitions."""

    def __init__(self) -> None:
        self._factories: dict[str, MiddlewareFactory] = {}

    def register(self, name: str, factory: MiddlewareFactory) -> None:
        normalized = name.strip()
        if not normalized:
            raise ValueError("Middleware name must not be empty")
        if normalized in self._factories:
            raise ValueError(f"Middleware {normalized!r} is already registered")
        self._factories[normalized] = factory

    def resolve_many(self, definitions: list[NamedComponentDefinition]) -> list[Any]:
        result: list[Any] = []
        for definition in definitions:
            factory = self._factories.get(definition.name)
            if factory is None:
                raise KeyError(f"Middleware {definition.name!r} is not registered")
            result.append(factory(dict(definition.config)))
        return result

    def validate_names(self, definitions: list[NamedComponentDefinition]) -> None:
        self.resolve_many(definitions)

    def contains(self, name: str) -> bool:
        return name in self._factories

    def list_names(self) -> list[str]:
        return sorted(self._factories)


def create_tool_audit_middleware(config: dict[str, Any]) -> Any:
    include_args = bool(config.get("include_args", False))
    include_result = bool(config.get("include_result", False))

    @wrap_tool_call
    async def tool_audit(
        request: Any,
        handler: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        tool_name = getattr(request, "name", type(request).__name__)
        if include_args:
            logger.info("Agent tool call started: tool=%s args=%r", tool_name, request)
        else:
            logger.info("Agent tool call started: tool=%s", tool_name)

        result = await handler(request)
        if include_result:
            logger.info("Agent tool call completed: tool=%s result=%r", tool_name, result)
        else:
            logger.info("Agent tool call completed: tool=%s", tool_name)
        return result

    return tool_audit


def create_tool_retry_middleware(config: dict[str, Any]) -> Any:
    return ToolRetryMiddleware(
        max_retries=int(config.get("max_retries", 2)),
        tools=list(config.get("tools", [])) or None,
        on_failure=str(config.get("on_failure", "continue")),
        backoff_factor=float(config.get("backoff_factor", 2.0)),
        initial_delay=float(config.get("initial_delay", 1.0)),
        max_delay=float(config.get("max_delay", 60.0)),
        jitter=bool(config.get("jitter", True)),
    )


def create_model_call_limit_middleware(config: dict[str, Any]) -> Any:
    thread_limit = config.get("thread_limit")
    run_limit = config.get("run_limit")
    return ModelCallLimitMiddleware(
        thread_limit=int(thread_limit) if thread_limit is not None else None,
        run_limit=int(run_limit) if run_limit is not None else None,
        exit_behavior=str(config.get("exit_behavior", "end")),
    )


def create_tool_call_limit_middleware(config: dict[str, Any]) -> Any:
    thread_limit = config.get("thread_limit")
    run_limit = config.get("run_limit")
    tool_name = config.get("tool_name")
    return ToolCallLimitMiddleware(
        tool_name=str(tool_name) if tool_name is not None else None,
        thread_limit=int(thread_limit) if thread_limit is not None else None,
        run_limit=int(run_limit) if run_limit is not None else None,
        exit_behavior=str(config.get("exit_behavior", "continue")),
    )


def create_model_retry_middleware(config: dict[str, Any]) -> Any:
    return ModelRetryMiddleware(
        max_retries=int(config.get("max_retries", 2)),
        on_failure=str(config.get("on_failure", "continue")),
        backoff_factor=float(config.get("backoff_factor", 2.0)),
        initial_delay=float(config.get("initial_delay", 1.0)),
        max_delay=float(config.get("max_delay", 60.0)),
        jitter=bool(config.get("jitter", True)),
    )


def create_todo_list_middleware(config: dict[str, Any]) -> Any:
    kwargs: dict[str, Any] = {}
    if "system_prompt" in config:
        kwargs["system_prompt"] = str(config["system_prompt"])
    if "tool_description" in config:
        kwargs["tool_description"] = str(config["tool_description"])
    return TodoListMiddleware(**kwargs)


def create_pii_middleware(config: dict[str, Any]) -> Any:
    return PIIMiddleware(
        str(config.get("pii_type", "email")),
        strategy=str(config.get("strategy", "redact")),
        apply_to_input=bool(config.get("apply_to_input", True)),
        apply_to_output=bool(config.get("apply_to_output", False)),
        apply_to_tool_results=bool(config.get("apply_to_tool_results", False)),
    )


def create_human_in_the_loop_middleware(config: dict[str, Any]) -> Any:
    interrupt_on = config.get("interrupt_on", {})
    if not isinstance(interrupt_on, dict):
        raise ValueError("human_in_the_loop interrupt_on must be an object")
    return HumanInTheLoopMiddleware(
        interrupt_on=interrupt_on,
        description_prefix=str(
            config.get("description_prefix", "Tool execution requires approval")
        ),
    )
