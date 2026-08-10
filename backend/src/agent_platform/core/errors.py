from __future__ import annotations

from enum import StrEnum
from typing import Any

from fastapi import status


class ErrorCode(StrEnum):
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    AUTH_INACTIVE_USER = "AUTH_INACTIVE_USER"
    AUTH_REFRESH_REVOKED = "AUTH_REFRESH_REVOKED"
    AUTH_FORBIDDEN = "AUTH_FORBIDDEN"

    USER_NOT_FOUND = "USER_NOT_FOUND"
    USER_ALREADY_EXISTS = "USER_ALREADY_EXISTS"
    USER_LAST_ADMIN = "USER_LAST_ADMIN"

    AGENT_NOT_FOUND = "AGENT_NOT_FOUND"
    AGENT_ALREADY_EXISTS = "AGENT_ALREADY_EXISTS"
    AGENT_ID_VERSION_MISMATCH = "AGENT_ID_VERSION_MISMATCH"
    AGENT_LAST_DEFINITION = "AGENT_LAST_DEFINITION"
    CONFIG_VALIDATION_FAILED = "CONFIG_VALIDATION_FAILED"
    CONFIG_LOCKED = "CONFIG_LOCKED"
    CONFIG_WRITE_FAILED = "CONFIG_WRITE_FAILED"

    MCP_CONFIGURATION_INVALID = "MCP_CONFIGURATION_INVALID"
    A2A_CONFIGURATION_INVALID = "A2A_CONFIGURATION_INVALID"

    RUN_STALE = "RUN_STALE"
    THREAD_START_BUSY = "THREAD_START_BUSY"
    MESSAGE_IN_PROGRESS = "MESSAGE_IN_PROGRESS"
    AGENT_MISMATCH = "AGENT_MISMATCH"
    PROTOCOL_CONFIGURATION_INVALID = "PROTOCOL_CONFIGURATION_INVALID"

    REQUEST_VALIDATION_FAILED = "REQUEST_VALIDATION_FAILED"
    REQUEST_BAD_INPUT = "REQUEST_BAD_INPUT"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    RATE_LIMITED = "RATE_LIMITED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AgentPlatformError(RuntimeError):
    """Base typed application error exposed through the API error envelope."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(
        self,
        message: str,
        *,
        details: Any | None = None,
        code: ErrorCode | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class AuthenticationError(AgentPlatformError):
    code = ErrorCode.AUTH_INVALID_CREDENTIALS
    status_code = status.HTTP_401_UNAUTHORIZED


class AuthorizationError(AgentPlatformError):
    code = ErrorCode.AUTH_FORBIDDEN
    status_code = status.HTTP_403_FORBIDDEN


class ResourceNotFoundError(AgentPlatformError):
    code = ErrorCode.RESOURCE_NOT_FOUND
    status_code = status.HTTP_404_NOT_FOUND


class ResourceConflictError(AgentPlatformError):
    status_code = status.HTTP_409_CONFLICT


class ConfigurationValidationError(AgentPlatformError):
    code = ErrorCode.CONFIG_VALIDATION_FAILED
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT


class ConfigurationLockedError(AgentPlatformError):
    code = ErrorCode.CONFIG_LOCKED
    status_code = status.HTTP_423_LOCKED


class StaleRunError(AgentPlatformError):
    code = ErrorCode.RUN_STALE
    status_code = status.HTTP_409_CONFLICT


class ThreadStartBusyError(AgentPlatformError):
    code = ErrorCode.THREAD_START_BUSY
    status_code = status.HTTP_409_CONFLICT


class AgentDefinitionNotFoundError(ResourceNotFoundError):
    code = ErrorCode.AGENT_NOT_FOUND


class AgentMismatchError(AgentPlatformError):
    code = ErrorCode.AGENT_MISMATCH
    status_code = status.HTTP_409_CONFLICT


class ProtocolConfigurationError(ConfigurationValidationError):
    code = ErrorCode.PROTOCOL_CONFIGURATION_INVALID
