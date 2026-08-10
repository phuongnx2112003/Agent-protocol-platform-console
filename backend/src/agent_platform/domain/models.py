from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class MessageMode(StrEnum):
    AUTO = "auto"
    MERGE_CURRENT = "merge_current"
    ANSWER_SEPARATELY = "answer_separately"
    LATEST_ONLY = "latest_only"


class SteeringMode(StrEnum):
    MERGE_CURRENT = "merge_current"
    LATEST_ONLY = "latest_only"
    CANCEL = "cancel"


class RunStatus(StrEnum):
    STARTING = "starting"
    RUNNING = "running"
    DRAIN_REQUESTED = "drain_requested"
    DRAINED = "drained"
    INTERRUPTED = "interrupted"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ORPHANED = "orphaned"
    BLOCKED = "blocked"


class AgentRef(BaseModel):
    agent_id: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    version: int = Field(ge=1)


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=50_000)
    mode: MessageMode = MessageMode.AUTO
    agent_id: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    agent_version: int | None = Field(default=None, ge=1)
    client_message_id: str = Field(
        default_factory=lambda: str(uuid4()), min_length=1, max_length=200
    )
    target_run_id: str | None = Field(default=None, max_length=200)
    context: dict[str, Any] = Field(default_factory=dict)


class MessageResponse(BaseModel):
    thread_id: str
    client_message_id: str
    requested_mode: MessageMode
    resolved_mode: MessageMode
    action: str
    agent: AgentRef
    active_run_id: str | None = None
    command_id: str | None = None


class ThreadCreateRequest(BaseModel):
    agent_id: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    agent_version: int | None = Field(default=None, ge=1)


class ThreadResponse(BaseModel):
    thread_id: str
    owner_user_id: str
    tenant_id: str | None
    agent: AgentRef
    status: str
    created_at: str
    updated_at: str


class QueueActionRequest(BaseModel):
    action: Literal["retry_failed", "skip_failed", "cancel_pending", "resume_queue"]


class CancelResponse(BaseModel):
    thread_id: str
    action: str
    active_run_id: str | None = None
    command_id: str | None = None


class ActiveRun(BaseModel):
    thread_id: str
    checkpoint_thread_id: str
    run_id: str
    owner_id: str
    agent_id: str
    agent_version: int
    status: RunStatus
    started_at: str


class PendingTurn(BaseModel):
    message_id: str = Field(default_factory=lambda: str(uuid4()))
    content: str
    client_message_id: str
    agent_id: str
    agent_version: int
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class RunDispatchRequest(BaseModel):
    run_id: str
    thread_id: str
    turn: PendingTurn


class SteeringCommand(BaseModel):
    command_id: str = Field(default_factory=lambda: str(uuid4()))
    thread_id: str
    target_run_id: str
    mode: SteeringMode
    content: str | None = None
    client_message_id: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)


class AgentEvent(BaseModel):
    event_version: int = 1
    thread_id: str
    run_id: str | None
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_iso)
