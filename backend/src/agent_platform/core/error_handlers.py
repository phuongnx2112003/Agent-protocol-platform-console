from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from agent_platform.core.errors import AgentPlatformError, ErrorCode

logger = logging.getLogger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _payload(
    request: Request,
    *,
    code: str,
    message: str,
    details: Any | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": _request_id(request),
        }
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AgentPlatformError)
    async def handle_platform_error(
        request: Request,
        exc: AgentPlatformError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(
                request,
                code=exc.code.value,
                message=exc.message,
                details=exc.details,
            ),
            headers={"WWW-Authenticate": "Bearer"}
            if exc.status_code == 401
            else None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_payload(
                request,
                code=ErrorCode.REQUEST_VALIDATION_FAILED.value,
                message="Request validation failed",
                details=exc.errors(),
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_error(
        request: Request,
        exc: HTTPException,
    ) -> JSONResponse:
        detail = exc.detail
        message = detail if isinstance(detail, str) else "HTTP request failed"
        code_by_status = {
            400: ErrorCode.REQUEST_BAD_INPUT,
            401: ErrorCode.AUTH_TOKEN_INVALID,
            403: ErrorCode.AUTH_FORBIDDEN,
            404: ErrorCode.RESOURCE_NOT_FOUND,
            405: ErrorCode.METHOD_NOT_ALLOWED,
            409: ErrorCode.RESOURCE_CONFLICT,
            422: ErrorCode.REQUEST_VALIDATION_FAILED,
            429: ErrorCode.RATE_LIMITED,
            503: ErrorCode.SERVICE_UNAVAILABLE,
        }
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(
                request,
                code=code_by_status.get(
                    exc.status_code,
                    ErrorCode.INTERNAL_ERROR,
                ).value,
                message=message,
                details=None if isinstance(detail, str) else detail,
            ),
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        logger.exception(
            "Unhandled request exception",
            extra={"request_id": _request_id(request)},
        )
        return JSONResponse(
            status_code=500,
            content=_payload(
                request,
                code=ErrorCode.INTERNAL_ERROR.value,
                message="An unexpected internal error occurred",
            ),
        )
