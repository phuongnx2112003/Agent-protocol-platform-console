from __future__ import annotations

import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class A2ABearerAuthMiddleware:
    def __init__(self, app: ASGIApp, *, tokens: list[str]) -> None:
        self.app = app
        self._tokens = tuple(tokens)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._is_public(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        authorization = Headers(scope=scope).get("authorization", "")
        scheme, _, value = authorization.partition(" ")
        valid = scheme.casefold() == "bearer" and any(
            secrets.compare_digest(value, token) for token in self._tokens
        )
        if not valid:
            response = JSONResponse(
                {"error": {"code": "A2A_UNAUTHORIZED", "message": "Bearer token required"}},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _is_public(path: str) -> bool:
        return path.startswith("/.well-known/")
