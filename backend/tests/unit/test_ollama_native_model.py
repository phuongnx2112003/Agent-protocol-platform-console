from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent_platform.application.agents.custom_models import ChatOllamaNativeReasoning


def test_payload_uses_ollama_native_thinking_shape() -> None:
    model = ChatOllamaNativeReasoning(
        model="nemotron-3-super:cloud",
        base_url="https://ollama.com",
        enable_thinking=True,
        request_options={"keep_alive": "5m"},
    )

    payload = model._build_payload(  # noqa: SLF001 - adapter contract test
        [HumanMessage(content="hello")],
        stop=None,
        stream=True,
        kwargs={},
    )

    assert payload["think"] is True
    assert payload["stream"] is True
    assert payload["messages"] == [{"role": "user", "content": "hello"}]
    assert payload["keep_alive"] == "5m"


def test_reasoning_and_answer_are_emitted_as_separate_chunks() -> None:
    model = ChatOllamaNativeReasoning(model="example")

    reasoning_chunks = list(
        model._chunks_from_data(  # noqa: SLF001 - adapter contract test
            {"message": {"thinking": "inspect", "content": ""}},
            run_manager=None,
        )
    )
    answer_chunks = list(
        model._chunks_from_data(  # noqa: SLF001 - adapter contract test
            {"message": {"thinking": "", "content": "result"}},
            run_manager=None,
        )
    )

    reasoning = reasoning_chunks[0].message
    answer = answer_chunks[0].message
    assert reasoning.content == ""
    assert reasoning.additional_kwargs["reasoning_content"] == "inspect"
    assert reasoning.response_metadata["_custom_channel"] == "reasoning"
    assert answer.content == "result"
    assert answer.response_metadata["_custom_channel"] == "answer"


def test_tool_calls_use_langchain_tool_call_chunks() -> None:
    model = ChatOllamaNativeReasoning(model="example")

    chunks = list(
        model._chunks_from_data(  # noqa: SLF001 - adapter contract test
            {
                "message": {
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "function": {
                                "name": "search_web",
                                "arguments": {"query": "AI"},
                            },
                        }
                    ]
                }
            },
            run_manager=None,
        )
    )

    tool_chunk = chunks[0].message.tool_call_chunks[0]
    assert tool_chunk["name"] == "search_web"
    assert tool_chunk["args"] == '{"query":"AI"}'
    assert tool_chunk["id"] == "call-1"


def test_tool_history_uses_ollama_native_argument_objects() -> None:
    model = ChatOllamaNativeReasoning(model="example")

    messages = model._convert_messages(  # noqa: SLF001 - adapter contract test
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call-1",
                        "name": "search_web",
                        "args": {"query": "AI"},
                        "type": "tool_call",
                    }
                ],
            ),
            ToolMessage(
                content="result",
                name="search_web",
                tool_call_id="call-1",
            ),
        ]
    )

    assert messages[0]["tool_calls"][0]["function"]["arguments"] == {"query": "AI"}
    assert messages[0]["tool_calls"][0]["function"]["index"] == 0
    assert messages[1]["tool_name"] == "search_web"


def test_empty_terminal_frame_still_emits_a_generation_chunk() -> None:
    model = ChatOllamaNativeReasoning(model="example")

    chunks = list(
        model._chunks_from_data(  # noqa: SLF001 - adapter contract test
            {"message": {"role": "assistant", "content": ""}, "done": True},
            run_manager=None,
        )
    )

    assert len(chunks) == 1
    assert chunks[0].message.content == ""
    assert chunks[0].message.response_metadata["done"] is True
