import pytest

ag_ui = pytest.importorskip("ag_ui")

from agent_platform.domain.models import AgentEvent  # noqa: E402
from agent_platform.protocols.ag_ui.mapper import AGUIRunMapper  # noqa: E402


def test_mapper_emits_text_lifecycle() -> None:
    mapper = AGUIRunMapper("thread", "agui-run", "client-message")
    mapper.map(
        AgentEvent(
            thread_id="thread",
            run_id="internal-run",
            event_type="run_started",
            payload={"client_message_id": "client-message"},
        )
    )
    events, finished = mapper.map(
        AgentEvent(
            thread_id="thread",
            run_id="internal-run",
            event_type="message_chunk",
            payload={"content": "hello"},
        )
    )
    assert [event.type.value for event in events] == [
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
    ]
    assert finished is False
