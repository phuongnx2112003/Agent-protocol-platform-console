from __future__ import annotations

import asyncio
from typing import Annotated

import pytest

pytest.importorskip("langgraph")

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphDrained
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import RunControl
from typing_extensions import TypedDict


def append_list(left: list[str] | None, right: list[str] | None) -> list[str]:
    return (left or []) + (right or [])


class DrainState(TypedDict):
    values: Annotated[list[str], append_list]


async def first_node(state: DrainState) -> dict[str, list[str]]:
    await asyncio.sleep(0.05)
    return {"values": ["old-step"]}


async def final_node(state: DrainState) -> dict[str, list[str]]:
    return {"values": [f"final:{'|'.join(state['values'])}"]}


def create_test_graph():
    builder = StateGraph(DrainState)
    builder.add_node("first", first_node)
    builder.add_node("final", final_node)
    builder.add_edge(START, "first")
    builder.add_edge("first", "final")
    builder.add_edge("final", END)
    return builder.compile(checkpointer=InMemorySaver())


async def drain_after_delay(control: RunControl) -> None:
    await asyncio.sleep(0.01)
    control.request_drain("test")


@pytest.mark.asyncio
async def test_merge_forks_from_drained_checkpoint() -> None:
    graph = create_test_graph()
    thread_config = {"configurable": {"thread_id": "merge"}}
    base_config = await graph.aupdate_state(thread_config, {"values": []})
    control = RunControl()
    asyncio.create_task(drain_after_delay(control))

    with pytest.raises(GraphDrained):
        async for _ in graph.astream(
            {"values": ["old-input"]},
            config=base_config,
            stream_mode="updates",
            control=control,
        ):
            pass

    drained = await graph.aget_state(thread_config)
    assert drained.next == ("final",)

    async for _ in graph.astream(
        {"values": ["new-supplement"]},
        config=drained.config,
        stream_mode="updates",
    ):
        pass

    latest = await graph.aget_state(thread_config)
    assert "old-input" in latest.values["values"]
    assert "old-step" in latest.values["values"]
    assert "new-supplement" in latest.values["values"]


@pytest.mark.asyncio
async def test_latest_only_forks_from_pre_run_checkpoint() -> None:
    graph = create_test_graph()
    thread_config = {"configurable": {"thread_id": "latest"}}
    base_config = await graph.aupdate_state(thread_config, {"values": []})
    control = RunControl()
    asyncio.create_task(drain_after_delay(control))

    with pytest.raises(GraphDrained):
        async for _ in graph.astream(
            {"values": ["old-input"]},
            config=base_config,
            stream_mode="updates",
            control=control,
        ):
            pass

    async for _ in graph.astream(
        {"values": ["new-only"]},
        config=base_config,
        stream_mode="updates",
    ):
        pass

    latest = await graph.aget_state(thread_config)
    assert "new-only" in latest.values["values"]
    assert "old-input" not in latest.values["values"]
