from __future__ import annotations

from typing import Any

BASIC_CATALOG_ID = "basic-v1"

BASIC_CATALOG: dict[str, Any] = {
    "catalogId": BASIC_CATALOG_ID,
    "protocolVersion": "v0.9.1",
    "components": {
        "Column": {
            "description": "Vertical layout container",
            "properties": {"children": {"type": "array"}, "gap": {"type": "number"}},
        },
        "Row": {
            "description": "Horizontal layout container",
            "properties": {"children": {"type": "array"}, "gap": {"type": "number"}},
        },
        "Card": {
            "description": "Trusted card container",
            "properties": {"children": {"type": "array"}, "title": {"type": "string"}},
        },
        "Text": {
            "description": "Plain text rendered by the client",
            "properties": {"text": {"type": "string"}, "variant": {"type": "string"}},
        },
        "Button": {
            "description": "Client-controlled server action button",
            "properties": {
                "label": {"type": "string"},
                "action": {
                    "type": "object",
                    "description": "A2UI action definition; no executable code is allowed",
                },
            },
        },
        "Progress": {
            "description": "Progress indicator",
            "properties": {"value": {"type": "number"}, "label": {"type": "string"}},
        },
    },
}


class A2UICatalogRegistry:
    def __init__(self) -> None:
        self._catalogs = {BASIC_CATALOG_ID: BASIC_CATALOG}

    def get(self, catalog_id: str) -> dict[str, Any]:
        catalog = self._catalogs.get(catalog_id)
        if catalog is None:
            raise KeyError(f"A2UI catalog {catalog_id!r} is not registered")
        return catalog

    def list_ids(self) -> list[str]:
        return sorted(self._catalogs)

    def validate_component_names(
        self,
        *,
        catalog_id: str,
        component_names: list[str],
    ) -> None:
        catalog = self.get(catalog_id)
        supported = set(catalog.get("components", {}))
        unknown = sorted(set(component_names) - supported)
        if unknown:
            raise ValueError(
                f"A2UI catalog {catalog_id!r} does not contain component(s): "
                + ", ".join(unknown)
            )
