from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

A2UI_VERSION = "v0.9.1"
A2UI_MIME_TYPE = "application/a2ui+json"


class A2UIComponent(BaseModel):
    """Catalog component.

    Catalog-specific properties are deliberately allowed, but the component
    name itself is validated against the trusted server-side catalog before
    publication.
    """

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    component: str = Field(min_length=1)


class CreateSurfacePayload(BaseModel):
    surfaceId: str = Field(min_length=1)
    catalogId: str = Field(min_length=1)
    theme: dict[str, Any] | None = None
    sendDataModel: bool | None = None


class UpdateComponentsPayload(BaseModel):
    surfaceId: str = Field(min_length=1)
    components: list[A2UIComponent] = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def flatten_nested_components(cls, value: Any) -> Any:
        """Accept the common LLM shape using props and nested child objects.

        The renderer contract is deliberately flat: component properties live at
        the component root and ``children`` contains component IDs. Models often
        produce a React-like ``props.children`` tree, so normalize it at the
        protocol boundary instead of publishing a valid-looking blank surface.
        """
        if not isinstance(value, dict) or not isinstance(value.get("components"), list):
            return value
        normalized = dict(value)
        flattened: list[dict[str, Any]] = []
        for component in value["components"]:
            flattened.extend(_flatten_component(component))
        normalized["components"] = flattened
        return normalized

    @model_validator(mode="after")
    def validate_component_graph(self) -> UpdateComponentsPayload:
        ids = [component.id for component in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("A2UI component IDs must be unique within an update")
        return self


class UpdateDataModelPayload(BaseModel):
    surfaceId: str = Field(min_length=1)
    path: str = "/"
    value: Any = None


class DeleteSurfacePayload(BaseModel):
    surfaceId: str = Field(min_length=1)


class A2UIMessage(BaseModel):
    """A2UI v0.9.1 server-to-client envelope.

    Exactly one operation is allowed. The envelope intentionally contains
    declarative JSON only; executable JavaScript is never accepted.
    """

    version: Literal["v0.9.1"] = A2UI_VERSION
    createSurface: CreateSurfacePayload | None = None
    updateComponents: UpdateComponentsPayload | None = None
    updateDataModel: UpdateDataModelPayload | None = None
    deleteSurface: DeleteSurfacePayload | None = None

    @model_validator(mode="after")
    def exactly_one_operation(self) -> A2UIMessage:
        operations = [
            self.createSurface,
            self.updateComponents,
            self.updateDataModel,
            self.deleteSurface,
        ]
        if sum(item is not None for item in operations) != 1:
            raise ValueError("An A2UI message must contain exactly one operation")
        return self

    @property
    def operation(self) -> str:
        for name in (
            "createSurface",
            "updateComponents",
            "updateDataModel",
            "deleteSurface",
        ):
            if getattr(self, name) is not None:
                return name
        raise RuntimeError("Validated A2UI message has no operation")

    @property
    def surface_id(self) -> str:
        payload = (
            self.createSurface
            or self.updateComponents
            or self.updateDataModel
            or self.deleteSurface
        )
        if payload is None:
            raise RuntimeError("Validated A2UI message has no payload")
        return payload.surfaceId


class A2UIAction(BaseModel):
    """A2UI v0.9.1 client-to-server action payload."""

    name: str = Field(min_length=1, max_length=200)
    surfaceId: str = Field(min_length=1)
    sourceComponentId: str = Field(min_length=1)
    timestamp: datetime
    context: dict[str, Any] = Field(default_factory=dict)


class A2UIActionEnvelope(BaseModel):
    version: Literal["v0.9.1"] = A2UI_VERSION
    action: A2UIAction


class A2UIPublishRequest(BaseModel):
    run_id: str | None = None
    messages: list[A2UIMessage] = Field(min_length=1, max_length=100)


class A2UIActionRequest(BaseModel):
    message: A2UIActionEnvelope
    data_model: dict[str, Any] | None = None
    agent_id: str | None = Field(
        default=None,
        pattern=r"^[a-z0-9][a-z0-9_-]*$",
    )
    agent_version: int | None = Field(default=None, ge=1)
    target_run_id: str | None = None


def _flatten_component(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, dict):
        return [value]

    component = dict(value)
    props = component.pop("props", None)
    if isinstance(props, dict):
        component = {**props, **component}

    children = component.get("children")
    descendants: list[dict[str, Any]] = []
    if isinstance(children, list):
        child_ids: list[str] = []
        for child in children:
            if isinstance(child, dict):
                normalized_children = _flatten_component(child)
                if normalized_children:
                    child_id = normalized_children[0].get("id")
                    if child_id:
                        child_ids.append(str(child_id))
                    descendants.extend(normalized_children)
            elif isinstance(child, str):
                child_ids.append(child)
        component["children"] = child_ids

    if component.get("component") == "Button" and "label" not in component:
        component["label"] = component.get("text", "Thực hiện")
    if isinstance(component.get("action"), str):
        component["action"] = {"name": component["action"]}

    return [component, *descendants]
