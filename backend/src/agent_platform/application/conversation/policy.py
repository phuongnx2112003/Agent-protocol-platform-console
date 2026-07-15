from __future__ import annotations

import re
from dataclasses import dataclass

from agent_platform.domain.models import MessageMode


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    mode: MessageMode
    confidence: float
    reason: str


class MessagePolicyResolver:
    _LATEST_PATTERNS = (
        r"\bkhông cần\b",
        r"\bdừng\b",
        r"\bbỏ qua\b",
        r"\bđừng\b",
        r"\bthay bằng\b",
        r"\bđổi sang\b",
        r"\bchỉ cần\b",
        r"\blàm lại\b",
    )
    _MERGE_PATTERNS = (
        r"\bbổ sung\b",
        r"\bthêm phần\b",
        r"\bngoài ra\b",
        r"\bnhớ thêm\b",
        r"\bbao gồm cả\b",
        r"\bgiữ nguyên.*nhưng\b",
    )
    _SEPARATE_PATTERNS = (
        r"\bsau đó\b",
        r"\btiếp theo\b",
        r"\bkhi xong\b",
        r"\bsau khi hoàn thành\b",
        r"\bcâu hỏi khác\b",
    )

    def resolve(
        self, *, requested_mode: MessageMode, content: str, has_active_run: bool
    ) -> PolicyDecision:
        if not has_active_run:
            return PolicyDecision(
                MessageMode.ANSWER_SEPARATELY,
                1.0,
                "No active run; the message starts a new run.",
            )
        if requested_mode != MessageMode.AUTO:
            return PolicyDecision(requested_mode, 1.0, "Explicit client policy.")

        normalized = " ".join(content.casefold().split())
        for pattern in self._LATEST_PATTERNS:
            if re.search(pattern, normalized):
                return PolicyDecision(MessageMode.LATEST_ONLY, 0.9, "Replacement intent detected.")
        for pattern in self._SEPARATE_PATTERNS:
            if re.search(pattern, normalized):
                return PolicyDecision(
                    MessageMode.ANSWER_SEPARATELY, 0.85, "Sequential intent detected."
                )
        for pattern in self._MERGE_PATTERNS:
            if re.search(pattern, normalized):
                return PolicyDecision(
                    MessageMode.MERGE_CURRENT,
                    0.85,
                    "Supplemental intent detected.",
                )
        return PolicyDecision(
            MessageMode.ANSWER_SEPARATELY,
            0.4,
            "Ambiguous input is queued to avoid destructive interruption.",
        )
