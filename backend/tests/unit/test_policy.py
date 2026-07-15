from agent_platform.application.conversation.policy import MessagePolicyResolver
from agent_platform.domain.models import MessageMode


def test_explicit_policy_wins() -> None:
    decision = MessagePolicyResolver().resolve(
        requested_mode=MessageMode.MERGE_CURRENT,
        content="unrelated",
        has_active_run=True,
    )
    assert decision.mode == MessageMode.MERGE_CURRENT


def test_auto_latest_only() -> None:
    decision = MessagePolicyResolver().resolve(
        requested_mode=MessageMode.AUTO,
        content="Không cần Python nữa, đổi sang Java",
        has_active_run=True,
    )
    assert decision.mode == MessageMode.LATEST_ONLY


def test_auto_ambiguous_is_non_destructive() -> None:
    decision = MessagePolicyResolver().resolve(
        requested_mode=MessageMode.AUTO,
        content="MCP là gì?",
        has_active_run=True,
    )
    assert decision.mode == MessageMode.ANSWER_SEPARATELY
