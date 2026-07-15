from __future__ import annotations

from typing import Any

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import new_text_message
from a2a.types import Role, SendMessageRequest

from agent_platform.protocols.a2a.remotes import A2ARemoteRegistry


class A2AClientService:
    def __init__(self, registry: A2ARemoteRegistry) -> None:
        self._registry = registry

    async def send_text(self, *, remote_agent_id: str, text: str) -> list[dict[str, Any]]:
        remote = self._registry.get(remote_agent_id)
        async with httpx.AsyncClient(timeout=180.0) as http_client:
            resolver = A2ACardResolver(
                httpx_client=http_client,
                base_url=str(remote.base_url).rstrip("/"),
            )
            card = await resolver.get_agent_card()
            client = await create_client(
                agent=card,
                client_config=ClientConfig(streaming=True),
            )
            request = SendMessageRequest(
                message=new_text_message(text, role=Role.ROLE_USER)
            )
            chunks: list[dict[str, Any]] = []
            try:
                async for chunk in client.send_message(request):
                    if hasattr(chunk, "model_dump"):
                        chunks.append(chunk.model_dump(mode="json"))
                    else:
                        chunks.append({"value": str(chunk)})
            finally:
                await client.close()
            return chunks
