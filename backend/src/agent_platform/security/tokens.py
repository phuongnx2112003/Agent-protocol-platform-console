from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
from jwt import InvalidTokenError

from agent_platform.core.errors import AuthenticationError, ErrorCode
from agent_platform.security.models import Permission, Principal


class TokenService:
    def __init__(
        self,
        *,
        secret_key: str,
        algorithm: str,
        issuer: str,
        audience: str,
        access_minutes: int,
        refresh_days: int,
    ) -> None:
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._audience = audience
        self.access_seconds = access_minutes * 60
        self.refresh_seconds = refresh_days * 86_400

    def create_access_token(self, principal: Principal) -> str:
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "sub": principal.user_id,
            "username": principal.username,
            "name": principal.display_name,
            "role": principal.role,
            "permissions": sorted(item.value for item in principal.permissions),
            "tenant_id": principal.tenant_id,
            "type": "access",
            "jti": uuid4().hex,
            "iss": self._issuer,
            "aud": self._audience,
            "iat": now,
            "exp": now + timedelta(seconds=self.access_seconds),
        }
        return jwt.encode(payload, self._secret_key, algorithm=self._algorithm)

    def create_refresh_token(self, *, user_id: str, session_id: str) -> str:
        now = datetime.now(UTC)
        payload = {
            "sub": user_id,
            "sid": session_id,
            "type": "refresh",
            "jti": uuid4().hex,
            "iss": self._issuer,
            "aud": self._audience,
            "iat": now,
            "exp": now + timedelta(seconds=self.refresh_seconds),
        }
        return jwt.encode(payload, self._secret_key, algorithm=self._algorithm)

    def decode(self, token: str, *, expected_type: str) -> dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                self._secret_key,
                algorithms=[self._algorithm],
                audience=self._audience,
                issuer=self._issuer,
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError(
                "Authentication token has expired",
                code=ErrorCode.AUTH_TOKEN_EXPIRED,
            ) from exc
        except InvalidTokenError as exc:
            raise AuthenticationError(
                "Authentication token is invalid",
                code=ErrorCode.AUTH_TOKEN_INVALID,
            ) from exc
        if payload.get("type") != expected_type:
            raise AuthenticationError(
                "Authentication token type is invalid",
                code=ErrorCode.AUTH_TOKEN_INVALID,
            )
        return payload

    def principal_from_access_token(self, token: str) -> Principal:
        payload = self.decode(token, expected_type="access")
        try:
            role = str(payload["role"])
            permissions = frozenset(Permission(item) for item in payload["permissions"])
            return Principal(
                user_id=str(payload["sub"]),
                username=str(payload["username"]),
                display_name=str(payload.get("name") or payload["username"]),
                role=role,
                permissions=permissions,
                tenant_id=str(payload["tenant_id"]) if payload.get("tenant_id") else None,
                auth_source="local",
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError(
                "Authentication token claims are invalid",
                code=ErrorCode.AUTH_TOKEN_INVALID,
            ) from exc
