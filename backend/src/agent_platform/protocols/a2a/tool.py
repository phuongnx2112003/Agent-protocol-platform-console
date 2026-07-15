from __future__ import annotations

import json

from langchain_core.tools import tool

from agent_platform.protocols.a2a.client import A2AClientService


def create_delegate_to_a2a_tool(client: A2AClientService):
    @tool
    async def delegate_to_remote_agent(remote_agent_id: str, task: str) -> str:
        """Delegate a task to an allowlisted remote agent through A2A.

        Use the remote agent identifier configured by the platform. Arbitrary
        URLs are intentionally not accepted to prevent SSRF.
        """

        try:
            chunks = await client.send_text(
                remote_agent_id=remote_agent_id,
                text=task,
            )
        except Exception as exc:
            return f"Remote A2A delegation failed: {type(exc).__name__}: {exc}"
        return json.dumps(chunks, ensure_ascii=False)

    return delegate_to_remote_agent
