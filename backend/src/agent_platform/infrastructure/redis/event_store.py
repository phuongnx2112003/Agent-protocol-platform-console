from __future__ import annotations

import json
from collections.abc import AsyncIterator

from redis.asyncio import Redis

from agent_platform.domain.models import AgentEvent
from agent_platform.infrastructure.redis.keys import events_stream_key


class RedisEventStore:
    def __init__(self, redis: Redis, *, max_length: int) -> None:
        self._redis = redis
        self._max_length = max_length

    async def publish(self, event: AgentEvent) -> str:
        value = await self._redis.xadd(
            events_stream_key(event.thread_id),
            {
                "thread_id": event.thread_id,
                "run_id": event.run_id or "",
                "event_type": event.event_type,
                "payload": json.dumps(event.payload, ensure_ascii=False),
                "created_at": event.created_at,
            },
            maxlen=self._max_length,
            approximate=True,
        )
        return str(value)

    async def latest_id(self, thread_id: str) -> str:
        entries = await self._redis.xrevrange(events_stream_key(thread_id), count=1)
        return str(entries[0][0]) if entries else "0-0"

    async def list_threads(self, *, limit: int = 100) -> list[dict[str, str]]:
        prefix = "agent:thread:"
        suffix = ":events"
        result: list[dict[str, str]] = []
        async for raw_key in self._redis.scan_iter(match=f"{prefix}*{suffix}"):
            key = raw_key.decode() if isinstance(raw_key, bytes) else str(raw_key)
            if not key.startswith(prefix) or not key.endswith(suffix):
                continue
            thread_id = key[len(prefix) : -len(suffix)]
            latest = await self._redis.xrevrange(key, count=1)
            if not latest:
                continue
            event_id, fields = latest[0]
            decoded = {
                (k.decode() if isinstance(k, bytes) else str(k)): (
                    v.decode() if isinstance(v, bytes) else str(v)
                )
                for k, v in fields.items()
            }
            result.append(
                {
                    "thread_id": thread_id,
                    "latest_event_id": event_id.decode()
                    if isinstance(event_id, bytes)
                    else str(event_id),
                    "updated_at": decoded.get("created_at", ""),
                }
            )
        result.sort(key=lambda item: item["updated_at"], reverse=True)
        return result[:limit]

    async def stream(
        self, *, thread_id: str, last_event_id: str, block_ms: int = 15_000
    ) -> AsyncIterator[tuple[str, dict[str, str]]]:
        key = events_stream_key(thread_id)
        cursor = last_event_id
        while True:
            records = await self._redis.xread(streams={key: cursor}, count=100, block=block_ms)
            if not records:
                yield "", {}
                continue
            for _, entries in records:
                for event_id, fields in entries:
                    cursor = str(event_id)
                    yield cursor, fields

    async def history(self, thread_id: str) -> list[tuple[str, AgentEvent]]:
        records = await self._redis.xrange(events_stream_key(thread_id))
        return [
            (
                event_id.decode() if isinstance(event_id, bytes) else str(event_id),
                self.decode(fields),
            )
            for event_id, fields in records
        ]

    async def delete_thread(self, thread_id: str) -> None:
        """Delete the complete Redis event stream for a thread."""
        await self._redis.delete(events_stream_key(thread_id))

    @staticmethod
    def decode(fields: dict[str, str]) -> AgentEvent:
        return AgentEvent(
            thread_id=fields["thread_id"],
            run_id=fields.get("run_id") or None,
            event_type=fields["event_type"],
            payload=json.loads(fields.get("payload", "{}")),
            created_at=fields["created_at"],
        )
