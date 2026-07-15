from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_platform.application.agents.definitions import AgentDefinition


@dataclass(frozen=True, slots=True)
class ResolvedAgent:
    """Compiled graph bound to the immutable definition used for a run."""

    graph: Any
    definition: AgentDefinition
