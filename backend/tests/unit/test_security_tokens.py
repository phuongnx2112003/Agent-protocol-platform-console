from __future__ import annotations

import pytest

from agent_platform.core.errors import AuthenticationError
from agent_platform.security.models import ROLE_PERMISSIONS, Principal, Role
from agent_platform.security.tokens import TokenService


def make_service() -> TokenService:
    return TokenService(
        secret_key="x" * 64,
        algorithm="HS256",
        issuer="issuer",
        audience="audience",
        access_minutes=30,
        refresh_days=7,
    )


def test_access_token_round_trip_preserves_rbac_claims() -> None:
    service = make_service()
    principal = Principal(
        user_id="user-1",
        username="alice",
        display_name="Alice",
        role=Role.EDITOR,
        permissions=ROLE_PERMISSIONS[Role.EDITOR],
    )

    decoded = service.principal_from_access_token(service.create_access_token(principal))

    assert decoded.user_id == principal.user_id
    assert decoded.role == Role.EDITOR
    assert decoded.permissions == principal.permissions


def test_refresh_token_cannot_be_used_as_access_token() -> None:
    service = make_service()
    token = service.create_refresh_token(user_id="user-1", session_id="session-1")

    with pytest.raises(AuthenticationError):
        service.principal_from_access_token(token)


def test_access_token_supports_database_backed_custom_role() -> None:
    service = make_service()
    principal = Principal(
        user_id="user-2",
        username="operator",
        display_name="Operator",
        role="agent-operator",
        permissions=ROLE_PERMISSIONS[Role.VIEWER],
    )

    decoded = service.principal_from_access_token(service.create_access_token(principal))

    assert decoded.role == "agent-operator"
    assert decoded.permissions == principal.permissions
