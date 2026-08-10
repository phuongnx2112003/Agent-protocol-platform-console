from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("deepagents")
pytest.importorskip("langchain_core")

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from agent_platform.application.agents.definitions import AgentDefinition
from agent_platform.application.agents.runtime_types import ResolvedAgent
from agent_platform.core.config import Settings
from agent_platform.domain.models import (
    ActiveRun,
    AgentEvent,
    PendingTurn,
    SteeringCommand,
    SteeringMode,
)
from agent_platform.runtime.worker import WorkerRuntime


def append_values(left: list[str] | None, right: list[str] | None) -> list[str]:
    return (left or []) + (right or [])


class RuntimeState(MessagesState):
    trace: Annotated[list[str], append_values]


async def plan_node(state: RuntimeState) -> dict[str, Any]:
    await asyncio.sleep(0.05)
    latest_human = next(
        message.content
        for message in reversed(state["messages"])
        if isinstance(message, HumanMessage)
    )
    return {
        "messages": [AIMessage(content=f"planned:{latest_human}")],
        "trace": [f"plan:{latest_human}"],
    }


async def final_node(state: RuntimeState) -> dict[str, Any]:
    await asyncio.sleep(0.01)
    return {"messages": [AIMessage(content="done")], "trace": ["done"]}


def create_runtime_graph():
    builder = StateGraph(RuntimeState)
    builder.add_node("plan", plan_node)
    builder.add_node("final", final_node)
    builder.add_edge(START, "plan")
    builder.add_edge("plan", "final")
    builder.add_edge("final", END)
    return builder.compile(checkpointer=InMemorySaver())


def create_definition() -> AgentDefinition:
    return AgentDefinition.model_validate(
        {
            "agent_id": "test",
            "version": 1,
            "name": "Test",
            "system_prompt": "Test",
            "model": {
                "model_name": "test",
                "api_key_secret": "TEST_KEY",
            },
        }
    )


@dataclass
class FakeAgentProvider:
    graph: Any

    async def get(self, agent_id: str, version: int | None = None) -> ResolvedAgent:
        assert agent_id == "test"
        assert version in {None, 1}
        return ResolvedAgent(graph=self.graph, definition=create_definition())


class FakeRepository:
    def __init__(self) -> None:
        self.active: dict[str, ActiveRun] = {}
        self.pending: dict[str, deque[PendingTurn]] = {}
        self.queue_status: dict[str, str] = {}

    async def set_active(self, active: ActiveRun) -> None:
        self.active[active.thread_id] = active

    async def clear_active_if_run(self, *, thread_id: str, run_id: str) -> bool:
        current = self.active.get(thread_id)
        if current and current.run_id == run_id:
            self.active.pop(thread_id, None)
            return True
        return False

    async def update_active_status(
        self,
        *,
        thread_id: str,
        run_id: str,
        status: str,
    ) -> bool:
        current = self.active.get(thread_id)
        if not current or current.run_id != run_id:
            return False
        self.active[thread_id] = current.model_copy(update={"status": status})
        return True

    async def enqueue_turn(self, thread_id: str, turn: PendingTurn) -> None:
        self.pending.setdefault(thread_id, deque()).append(turn)

    async def dequeue_turn(self, thread_id: str) -> PendingTurn | None:
        queue = self.pending.setdefault(thread_id, deque())
        return queue.popleft() if queue else None

    async def pending_count(self, thread_id: str) -> int:
        return len(self.pending.get(thread_id, ()))

    async def get_queue_status(self, thread_id: str) -> str:
        return self.queue_status.get(thread_id, "idle")

    async def set_queue_status(self, thread_id: str, status: str) -> None:
        self.queue_status[thread_id] = status

    async def set_worker_heartbeat(self, owner_id: str, ttl_seconds: int) -> None:
        return None

    async def read_commands(self, **_: Any):
        await asyncio.sleep(10)
        return "0-0", []

    @asynccontextmanager
    async def thread_start_lock(self, **_: Any) -> AsyncIterator[bool]:
        yield True


class FakeEventStore:
    def __init__(self) -> None:
        self.events: list[AgentEvent] = []
        self.condition = asyncio.Condition()

    async def publish(self, event: AgentEvent) -> str:
        async with self.condition:
            self.events.append(event)
            self.condition.notify_all()
        return str(len(self.events))

    async def wait_for(self, event_type: str, *, count: int = 1) -> list[AgentEvent]:
        async with self.condition:
            await asyncio.wait_for(
                self.condition.wait_for(
                    lambda: sum(e.event_type == event_type for e in self.events) >= count
                ),
                timeout=3,
            )
        return [e for e in self.events if e.event_type == event_type]


def make_settings() -> Settings:
    return Settings()


def make_turn(content: str, client_message_id: str) -> PendingTurn:
    return PendingTurn(
        content=content,
        client_message_id=client_message_id,
        agent_id="test",
        agent_version=1,
    )


@pytest.mark.asyncio
async def test_worker_merge_current_preserves_old_progress() -> None:
    graph = create_runtime_graph()
    repository = FakeRepository()
    events = FakeEventStore()
    worker = WorkerRuntime(
        agent_provider=FakeAgentProvider(graph),  # type: ignore[arg-type]
        repository=repository,  # type: ignore[arg-type]
        event_store=events,  # type: ignore[arg-type]
        settings=make_settings(),
    )

    old_run_id = await worker.start_thread(
        thread_id="merge-worker",
        turn=make_turn("old", "m1"),
    )
    await events.wait_for("run_started")
    await worker._handle_command(
        SteeringCommand(
            thread_id="merge-worker",
            target_run_id=old_run_id,
            mode=SteeringMode.MERGE_CURRENT,
            content="supplement",
            client_message_id="m2",
        )
    )
    await events.wait_for("thread_idle")

    snapshot = await graph.aget_state({"configurable": {"thread_id": "test:v1:merge-worker"}})
    human_contents = [
        message.content
        for message in snapshot.values["messages"]
        if isinstance(message, HumanMessage)
    ]
    assert human_contents == ["old", "supplement"]
    assert len([e for e in events.events if e.event_type == "run_started"]) == 2


@pytest.mark.asyncio
async def test_worker_latest_only_uses_pre_run_checkpoint() -> None:
    graph = create_runtime_graph()
    repository = FakeRepository()
    events = FakeEventStore()
    worker = WorkerRuntime(
        agent_provider=FakeAgentProvider(graph),  # type: ignore[arg-type]
        repository=repository,  # type: ignore[arg-type]
        event_store=events,  # type: ignore[arg-type]
        settings=make_settings(),
    )

    old_run_id = await worker.start_thread(
        thread_id="latest-worker",
        turn=make_turn("old", "m1"),
    )
    await events.wait_for("run_started")
    await worker._handle_command(
        SteeringCommand(
            thread_id="latest-worker",
            target_run_id=old_run_id,
            mode=SteeringMode.LATEST_ONLY,
            content="new-only",
            client_message_id="m2",
        )
    )
    await events.wait_for("thread_idle")

    snapshot = await graph.aget_state({"configurable": {"thread_id": "test:v1:latest-worker"}})
    human_contents = [
        message.content
        for message in snapshot.values["messages"]
        if isinstance(message, HumanMessage)
    ]
    assert human_contents == ["new-only"]


@pytest.mark.asyncio
async def test_worker_runs_separate_turn_from_fifo_queue() -> None:
    graph = create_runtime_graph()
    repository = FakeRepository()
    events = FakeEventStore()
    worker = WorkerRuntime(
        agent_provider=FakeAgentProvider(graph),  # type: ignore[arg-type]
        repository=repository,  # type: ignore[arg-type]
        event_store=events,  # type: ignore[arg-type]
        settings=make_settings(),
    )

    await worker.start_thread(
        thread_id="queue-worker",
        turn=make_turn("first", "m1"),
    )
    await events.wait_for("run_started")
    await repository.enqueue_turn("queue-worker", make_turn("second", "m2"))
    await events.wait_for("thread_idle")

    snapshot = await graph.aget_state({"configurable": {"thread_id": "test:v1:queue-worker"}})
    human_contents = [
        message.content
        for message in snapshot.values["messages"]
        if isinstance(message, HumanMessage)
    ]
    assert human_contents == ["first", "second"]
    assert len([e for e in events.events if e.event_type == "run_started"]) == 2
