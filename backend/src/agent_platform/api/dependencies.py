"""Backward-compatible imports for API dependencies."""

from agent_platform.security.dependencies import (
    audit_actor,
    current_principal,
    get_container,
    require_permission,
)

__all__ = [
    "audit_actor",
    "current_principal",
    "get_container",
    "require_permission",
]
