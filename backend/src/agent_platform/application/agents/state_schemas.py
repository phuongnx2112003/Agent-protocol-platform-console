from __future__ import annotations

from typing import Any

from deepagents import DeepAgentState


class PlatformAgentState(DeepAgentState, total=False):
    """Example extension point for domain-specific durable graph state.

    Add only serializable fields. Values are checkpointed by LangGraph and must
    remain backward compatible for threads created with older agent versions.
    """

    workflow_id: str
    custom_data: dict[str, Any]
