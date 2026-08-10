from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import jwt
from jwt import PyJWKClient

from agent_platform.core.errors import AuthenticationError, ErrorCode
from agent_platform.security.models import Permission, Principal, Role


class OIDCVerifier:
    """Validates externally issued JWTs using an OIDC/JWKS endpoint.

    Authorization remains platform-owned: external claims map to database roles.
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
        role_mapping: dict[str, str],
        role_resolver: Callable[[str], Awaitable[frozenset[Permission]]],
    ) -> None:
        self._client = PyJWKClient(jwks_url, cache_keys=True)
        self._issuer = issuer
        self._audience = audience
        self._algorithms = algorithms
        self._username_claim = username_claim
        self._display_name_claim = display_name_claim
        self._role_claim = role_claim
        self._role_mapping = role_mapping
        self._role_resolver = role_resolver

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
        candidates = [Role.VIEWER.value]
        for external_role in external_roles:
            mapped = self._role_mapping.get(str(external_role))
            if mapped is not None:
                candidates.append(mapped)
        role = Role.VIEWER.value
        permissions = await self._role_resolver(role)
        for candidate in candidates:
            try:
                candidate_permissions = await self._role_resolver(candidate)
            except Exception:
                continue
            if len(candidate_permissions) > len(permissions):
                role = candidate
                permissions = candidate_permissions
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
            permissions=permissions,
            auth_source="oidc",
        )
