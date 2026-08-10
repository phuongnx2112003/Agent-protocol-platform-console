from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from agent_platform.protocols.a2ui.catalog import A2UICatalogRegistry
from agent_platform.protocols.a2ui.models import A2UIActionEnvelope, A2UIMessage
from agent_platform.protocols.a2ui.tool import (
    _normalize_legacy_messages,
    _normalize_operation_envelopes,
)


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


def test_catalog_supports_real_input_fields() -> None:
    A2UICatalogRegistry().validate_component_names(
        catalog_id="basic-v1",
        component_names=["Card", "Input", "Button"],
    )


def test_nested_props_component_tree_is_flattened_for_the_renderer() -> None:
    message = A2UIMessage.model_validate(
        {
            "version": "v0.9.1",
            "updateComponents": {
                "surfaceId": "order_form_surface",
                "components": [
                    {
                        "id": "form_card",
                        "component": "Card",
                        "props": {
                            "children": [
                                {
                                    "id": "product",
                                    "component": "Input",
                                    "props": {
                                        "label": "Tên sản phẩm",
                                        "path": "/product",
                                    },
                                },
                                {
                                    "id": "submit",
                                    "component": "Button",
                                    "props": {"text": "Đặt hàng ngay"},
                                },
                            ]
                        },
                    }
                ],
            },
        }
    )

    update = message.updateComponents
    assert update is not None
    assert [component.id for component in update.components] == [
        "form_card",
        "product",
        "submit",
    ]
    assert update.components[0].model_extra["children"] == ["product", "submit"]
    assert update.components[2].model_extra["label"] == "Đặt hàng ngay"


def test_legacy_render_payload_is_normalized_to_safe_basic_components() -> None:
    normalized = _normalize_legacy_messages(
        [
            {
                "operation": "render",
                "component": "card",
                "props": {
                    "title": "Agent capabilities",
                    "content": [{"label": "Coding", "value": "Ready"}],
                },
            }
        ]
    )

    assert normalized is not None
    messages = [A2UIMessage.model_validate(item) for item in normalized]
    assert [message.operation for message in messages] == [
        "createSurface",
        "updateComponents",
    ]
    update = messages[1].updateComponents
    assert update is not None
    assert [item.component for item in update.components] == ["Card", "Text"]
    assert "Coding: Ready" in str(update.components[1].model_extra["text"])


def test_common_operation_envelope_and_component_props_are_normalized() -> None:
    normalized = _normalize_operation_envelopes(
        [
            {
                "version": "v0.9.1",
                "createSurface": {"surfaceId": "login_form", "catalogId": "basic-v1"},
            },
            {
                "version": "v0.9.1",
                "operation": "updateComponents",
                "surfaceId": "login_form",
                "components": [
                    {
                        "id": "submit",
                        "component": "Button",
                        "props": {"text": "Đăng nhập", "action": "submit_login"},
                    }
                ],
            },
        ]
    )

    messages = [A2UIMessage.model_validate(item) for item in normalized]
    update = messages[1].updateComponents
    assert update is not None
    assert messages[1].operation == "updateComponents"
    assert update.surfaceId == "login_form"
    assert update.components[0].model_extra["label"] == "Đăng nhập"
    assert update.components[0].model_extra["action"] == {"name": "submit_login"}
