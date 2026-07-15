from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from agent_platform.protocols.a2ui.catalog import A2UICatalogRegistry
from agent_platform.protocols.a2ui.models import A2UIActionEnvelope, A2UIMessage


def test_create_surface_is_valid() -> None:
    message = A2UIMessage.model_validate(
        {
            "version": "v0.9.1",
            "createSurface": {
                "surfaceId": "result",
                "catalogId": "basic-v1",
            },
        }
    )
    assert message.operation == "createSurface"
    assert message.surface_id == "result"


def test_update_components_allows_catalog_properties() -> None:
    message = A2UIMessage.model_validate(
        {
            "version": "v0.9.1",
            "updateComponents": {
                "surfaceId": "result",
                "components": [
                    {
                        "id": "root",
                        "component": "Card",
                        "title": "Architecture result",
                        "children": ["summary"],
                    }
                ],
            },
        }
    )
    assert message.updateComponents is not None
    assert message.updateComponents.components[0].model_extra["title"] == "Architecture result"


def test_exactly_one_operation_is_required() -> None:
    with pytest.raises(ValidationError):
        A2UIMessage.model_validate(
            {
                "version": "v0.9.1",
                "createSurface": {"surfaceId": "x", "catalogId": "basic-v1"},
                "deleteSurface": {"surfaceId": "x"},
            }
        )


def test_previous_a2ui_version_is_rejected() -> None:
    with pytest.raises(ValidationError):
        A2UIMessage.model_validate(
            {
                "version": "v0.9",
                "deleteSurface": {"surfaceId": "x"},
            }
        )


def test_action_envelope_is_valid() -> None:
    action = A2UIActionEnvelope.model_validate(
        {
            "version": "v0.9.1",
            "action": {
                "name": "approve_plan",
                "surfaceId": "result",
                "sourceComponentId": "approve",
                "timestamp": datetime.now(UTC).isoformat(),
                "context": {"approved": True},
            },
        }
    )
    assert action.action.name == "approve_plan"


def test_catalog_rejects_unknown_component() -> None:
    registry = A2UICatalogRegistry()
    with pytest.raises(ValueError, match="UnsafeWidget"):
        registry.validate_component_names(
            catalog_id="basic-v1",
            component_names=["Card", "UnsafeWidget"],
        )
