from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DefaultAgentContext(BaseModel):
    user_id: str | None = None
    tenant_id: str | None = None
    locale: str = "vi-VN"
    metadata: dict[str, Any] = Field(default_factory=dict)


class TechnicalAnswer(BaseModel):
    summary: str
    details: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class NamedObjectRegistry:
    def __init__(self, component_type: str) -> None:
        self._component_type = component_type
        self._items: dict[str, Any] = {}

    def register(self, name: str, value: Any) -> None:
        normalized = name.strip()
        if not normalized:
            raise ValueError(f"{self._component_type} name must not be empty")
        if normalized in self._items:
            raise ValueError(
                f"{self._component_type} {normalized!r} is already registered"
            )
        self._items[normalized] = value

    def resolve(self, name: str | None) -> Any | None:
        if name is None:
            return None
        try:
            return self._items[name]
        except KeyError as exc:
            raise KeyError(
                f"{self._component_type} {name!r} is not registered"
            ) from exc

    def contains(self, name: str | None) -> bool:
        return name is None or name in self._items

    def list_names(self) -> list[str]:
        return sorted(self._items)


class ModelRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Model")

    def replace_all(self, values: dict[str, Any]) -> None:
        self._items = dict(values)


class ResponseFormatRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Response format")


class StateSchemaRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("State schema")


class CheckpointerRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Checkpointer")


class SubagentRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Registered subagent")


class ContextSchemaRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Context schema")


class StoreRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Store")


class CacheRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Cache")


class BackendRegistry(NamedObjectRegistry):
    def __init__(self) -> None:
        super().__init__("Backend")
