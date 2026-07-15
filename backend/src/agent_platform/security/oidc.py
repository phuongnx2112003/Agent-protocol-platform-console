from __future__ import annotations

import asyncio
from typing import Any

import jwt
from jwt import PyJWKClient

from agent_platform.core.errors import AuthenticationError, ErrorCode
from agent_platform.security.models import ROLE_PERMISSIONS, Permission, Principal, Role


class OIDCVerifier:
    """Validates externally issued JWTs using an OIDC/JWKS endpoint.

    Authorization remains platform-owned: an external role claim is mapped to
    one of the platform's fixed roles, then expanded to the local permission set.
    """

    def __init__(
        self,
        *,
        jwks_url: str,
        issuer: str,
        audience: str,
        algorithms: list[str],
        username_claim: str,
        display_name_claim: str,
        role_claim: str,
        role_mapping: dict[str, Role],
    ) -> None:
        self._client = PyJWKClient(jwks_url, cache_keys=True)
        self._issuer = issuer
        self._audience = audience
        self._algorithms = algorithms
        self._username_claim = username_claim
        self._display_name_claim = display_name_claim
        self._role_claim = role_claim
        self._role_mapping = role_mapping

    async def principal(self, token: str) -> Principal:
        try:
            signing_key = await asyncio.to_thread(self._client.get_signing_key_from_jwt, token)
            payload: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
            )
        except Exception as exc:
            raise AuthenticationError(
                "OIDC token is invalid",
                code=ErrorCode.AUTH_TOKEN_INVALID,
            ) from exc

        external_roles = payload.get(self._role_claim, [])
        if isinstance(external_roles, str):
            external_roles = [external_roles]
        role = Role.VIEWER
        for external_role in external_roles:
            mapped = self._role_mapping.get(str(external_role))
            if mapped is not None and list(Role).index(mapped) > list(Role).index(role):
                role = mapped
        username = str(payload.get(self._username_claim) or payload.get("sub") or "")
        if not username:
            raise AuthenticationError(
                "OIDC token does not contain a user identity",
                code=ErrorCode.AUTH_TOKEN_INVALID,
            )
        return Principal(
            user_id=str(payload.get("sub") or username),
            username=username,
            display_name=str(payload.get(self._display_name_claim) or username),
            role=role,
            permissions=frozenset(Permission(item) for item in ROLE_PERMISSIONS[role]),
            auth_source="oidc",
        )
