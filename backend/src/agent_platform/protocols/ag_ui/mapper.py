from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from ag_ui.core import (
    CustomEvent,
    Event,
    EventType,
    RunErrorEvent,
    RunFinishedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)

from agent_platform.domain.models import AgentEvent


@dataclass(slots=True)
class AGUIRunMapper:
    agui_thread_id: str
    agui_run_id: str
    client_message_id: str
    internal_run_id: str | None = None
    assistant_message_id: str = field(default_factory=lambda: str(uuid4()))
    text_started: bool = False

    def map(self, event: AgentEvent) -> tuple[list[Event], bool]:
        result: list[Event] = []

        if event.event_type == "run_started" and (
            event.payload.get("client_message_id") == self.client_message_id
        ):
            self.internal_run_id = event.run_id
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name="platform.run.started",
                    value={
                        "internalRunId": event.run_id,
                        "agentId": event.payload.get("agent_id"),
                        "agentVersion": event.payload.get("agent_version"),
                    },
                )
            )
            return result, False

        if event.event_type in {"command_accepted", "message_queued"} and (
            event.payload.get("client_message_id") == self.client_message_id
        ):
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name=f"platform.{event.event_type}",
                    value=event.payload,
                )
            )
            return result, False

        if self.internal_run_id is None or event.run_id != self.internal_run_id:
            return result, False

        if event.event_type == "reasoning_chunk":
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name="platform.reasoning.chunk",
                    value={
                        "delta": _content_to_text(event.payload.get("content")),
                        "metadata": event.payload.get("metadata"),
                    },
                )
            )
            return result, False

        if event.event_type == "message_chunk":
            text = _content_to_text(event.payload.get("content"))
            if text:
                if not self.text_started:
                    self.text_started = True
                    result.append(
                        TextMessageStartEvent(
                            type=EventType.TEXT_MESSAGE_START,
                            message_id=self.assistant_message_id,
                            role="assistant",
                        )
                    )
                result.append(
                    TextMessageContentEvent(
                        type=EventType.TEXT_MESSAGE_CONTENT,
                        message_id=self.assistant_message_id,
                        delta=text,
                    )
                )
            tool_chunks = event.payload.get("tool_call_chunks")
            if tool_chunks:
                result.append(
                    CustomEvent(
                        type=EventType.CUSTOM,
                        name="platform.tool_call_chunks",
                        value=tool_chunks,
                    )
                )
            return result, False

        if event.event_type == "a2ui_message":
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name="a2ui",
                    value=event.payload.get("message"),
                )
            )
            return result, False

        if event.event_type == "graph_update":
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name="langgraph.update",
                    value=event.payload,
                )
            )
            return result, False

        if event.event_type == "run_completed":
            if self.text_started:
                result.append(
                    TextMessageEndEvent(
                        type=EventType.TEXT_MESSAGE_END,
                        message_id=self.assistant_message_id,
                    )
                )
            result.append(
                RunFinishedEvent(
                    type=EventType.RUN_FINISHED,
                    thread_id=self.agui_thread_id,
                    run_id=self.agui_run_id,
                    result={"internalRunId": self.internal_run_id},
                )
            )
            return result, True

        if event.event_type in {"run_failed", "run_cancelled"}:
            result.append(
                RunErrorEvent(
                    type=EventType.RUN_ERROR,
                    message=str(event.payload.get("message") or event.event_type),
                    code=str(event.payload.get("code")) if event.payload.get("code") else None,
                )
            )
            return result, True

        if event.event_type in {
            "drain_requested",
            "run_drained",
            "command_applied",
        }:
            result.append(
                CustomEvent(
                    type=EventType.CUSTOM,
                    name=f"platform.{event.event_type}",
                    value=event.payload,
                )
            )
        return result, False


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for item in content:
            if isinstance(item, str):
                pieces.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                pieces.append(item["text"])
        return "".join(pieces)
    return ""
