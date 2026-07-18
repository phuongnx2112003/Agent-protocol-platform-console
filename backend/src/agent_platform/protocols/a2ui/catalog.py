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
        "Stack": {
            "description": "Vertical stack layout",
            "properties": {"children": {"type": "array"}, "gap": {"type": "number"}},
        },
        "Row": {
            "description": "Horizontal layout container",
            "properties": {"children": {"type": "array"}, "gap": {"type": "number"}},
        },
        "Grid": {
            "description": "Responsive grid layout",
            "properties": {
                "children": {"type": "array"},
                "columns": {"type": "number"},
                "gap": {"type": "number"},
            },
        },
        "Card": {
            "description": "Trusted card container",
            "properties": {"children": {"type": "array"}, "title": {"type": "string"}},
        },
        "Text": {
            "description": "Plain text rendered by the client",
            "properties": {"text": {"type": "string"}, "variant": {"type": "string"}},
        },
        "Heading": {
            "description": "Heading level 1 through 6",
            "properties": {"text": {"type": "string"}, "level": {"type": "number"}},
        },
        "Divider": {"description": "Visual separator", "properties": {}},
        "Spacer": {
            "description": "Reserved vertical space",
            "properties": {"height": {"type": "number"}},
        },
        "Badge": {
            "description": "Compact status label",
            "properties": {"text": {"type": "string"}, "tone": {"type": "string"}},
        },
        "Alert": {
            "description": "Status or notification message",
            "properties": {
                "title": {"type": "string"},
                "text": {"type": "string"},
                "tone": {"type": "string"},
            },
        },
        "Input": {
            "description": "Editable form field bound to the surface data model",
            "properties": {
                "label": {"type": "string"},
                "path": {"type": "string"},
                "placeholder": {"type": "string"},
                "inputType": {
                    "type": "string",
                    "enum": ["text", "number", "email", "tel", "date", "password", "url"],
                },
                "required": {"type": "boolean"},
                "minLength": {"type": "number"},
                "maxLength": {"type": "number"},
            },
        },
        "Textarea": {
            "description": "Multiline editable field bound to the data model",
            "properties": {
                "label": {"type": "string"},
                "path": {"type": "string"},
                "placeholder": {"type": "string"},
                "rows": {"type": "number"},
                "required": {"type": "boolean"},
            },
        },
        "Select": {
            "description": "Select field bound to the data model",
            "properties": {
                "label": {"type": "string"},
                "path": {"type": "string"},
                "placeholder": {"type": "string"},
                "options": {"type": "array"},
            },
        },
        "Checkbox": {
            "description": "Boolean checkbox bound to the data model",
            "properties": {"label": {"type": "string"}, "path": {"type": "string"}},
        },
        "Button": {
            "description": "Client-controlled server action button",
            "properties": {
                "label": {"type": "string"},
                "action": {
                    "type": "object",
                    "description": "A2UI action definition; no executable code is allowed",
                },
                "variant": {"type": "string"},
                "disabled": {"type": "boolean"},
            },
        },
        "Link": {
            "description": "Safe external, mailto or telephone link",
            "properties": {"label": {"type": "string"}, "href": {"type": "string"}},
        },
        "Image": {
            "description": "Image from an HTTPS or data image source",
            "properties": {"src": {"type": "string"}, "alt": {"type": "string"}},
        },
        "Progress": {
            "description": "Progress indicator",
            "properties": {"value": {"type": "number"}, "label": {"type": "string"}},
        },
        "Spinner": {
            "description": "Loading indicator",
            "properties": {"label": {"type": "string"}},
        },
        "List": {
            "description": "Vertical collection of child components",
            "properties": {"children": {"type": "array"}},
        },
        "Table": {
            "description": "Data table with declarative columns and rows",
            "properties": {"columns": {"type": "array"}, "rows": {"type": "array"}},
        },
        "EmptyState": {
            "description": "Empty collection placeholder",
            "properties": {
                "title": {"type": "string"},
                "description": {"type": "string"},
                "children": {"type": "array"},
            },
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
                f"A2UI catalog {catalog_id!r} does not contain component(s): " + ", ".join(unknown)
            )
