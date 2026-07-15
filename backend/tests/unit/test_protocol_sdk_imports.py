import pytest


def test_a2a_sdk_expected_symbols() -> None:
    pytest.importorskip("a2a")
    from a2a.client import A2ACardResolver, ClientConfig, create_client
    from a2a.helpers import new_text_message
    from a2a.server.agent_execution import AgentExecutor

    assert A2ACardResolver is not None
    assert ClientConfig is not None
    assert create_client is not None
    assert new_text_message is not None
    assert AgentExecutor is not None


def test_ag_ui_sdk_expected_symbols() -> None:
    pytest.importorskip("ag_ui")
    from ag_ui.core import RunAgentInput, TextMessageContentEvent
    from ag_ui.encoder import EventEncoder

    assert RunAgentInput is not None
    assert TextMessageContentEvent is not None
    assert EventEncoder is not None
