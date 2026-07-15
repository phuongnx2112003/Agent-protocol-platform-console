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

    async def stream(
        self, *, thread_id: str, last_event_id: str, block_ms: int = 15_000
    ) -> AsyncIterator[tuple[str, dict[str, str]]]:
        key = events_stream_key(thread_id)
        cursor = last_event_id
        while True:
            records = await self._redis.xread(
                streams={key: cursor}, count=100, block=block_ms
            )
            if not records:
                yield "", {}
                continue
            for _, entries in records:
                for event_id, fields in entries:
                    cursor = str(event_id)
                    yield cursor, fields

    @staticmethod
    def decode(fields: dict[str, str]) -> AgentEvent:
        return AgentEvent(
            thread_id=fields["thread_id"],
            run_id=fields.get("run_id") or None,
            event_type=fields["event_type"],
            payload=json.loads(fields.get("payload", "{}")),
            created_at=fields["created_at"],
        )
