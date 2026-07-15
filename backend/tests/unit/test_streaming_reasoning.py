from __future__ import annotations

from langchain_core.messages import AIMessageChunk

from agent_platform.runtime.streaming import normalize_stream_item


def _event_map(item: object) -> dict[str, dict[str, object]]:
    return {event_type: payload for event_type, payload in normalize_stream_item(item)}


def test_custom_reasoning_channel_is_separated_from_answer() -> None:
    message = AIMessageChunk(
        content="",
        additional_kwargs={"reasoning_content": "considering options"},
        response_metadata={"_custom_channel": "reasoning"},
    )
    events = _event_map(
        {"type": "messages", "data": (message, {"langgraph_node": "model"})}
    )

    assert events["reasoning_chunk"]["content"] == "considering options"
    assert "message_chunk" not in events


def test_standard_content_blocks_split_reasoning_and_answer() -> None:
    message = AIMessageChunk(
        content=[
            {"type": "reasoning", "reasoning": "internal summary"},
            {"type": "text", "text": "final answer"},
        ],
        response_metadata={"output_version": "v1"},
    )
    events = _event_map({"type": "messages", "data": (message, {})})

    assert events["reasoning_chunk"]["content"] == "internal summary"
    assert events["message_chunk"]["content"] == "final answer"


def test_plain_answer_remains_message_chunk() -> None:
    message = AIMessageChunk(content="hello")
    events = _event_map({"type": "messages", "data": (message, {})})

    assert events["message_chunk"]["content"] == "hello"
    assert "reasoning_chunk" not in events
