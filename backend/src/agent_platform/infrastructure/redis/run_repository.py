from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

from agent_platform.domain.models import (
    ActiveRun,
    AgentRef,
    PendingTurn,
    RunDispatchRequest,
    SteeringCommand,
)
from agent_platform.infrastructure.redis.keys import (
    RUN_REQUESTS_GROUP,
    RUN_REQUESTS_STREAM_KEY,
    active_run_key,
    failed_turn_key,
    pending_turns_key,
    queue_status_key,
    thread_agent_binding_key,
    thread_start_lock_key,
    worker_commands_key,
    worker_heartbeat_key,
)

_COMPARE_AND_DELETE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""

_CLEAR_ACTIVE_IF_RUN = """
if redis.call('HGET', KEYS[1], 'run_id') == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


class RedisRunRepository:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def get_active(self, thread_id: str) -> ActiveRun | None:
        values = await self._redis.hgetall(active_run_key(thread_id))
        return ActiveRun.model_validate(values) if values else None

    async def set_active(self, active: ActiveRun) -> None:
        await self._redis.hset(
            active_run_key(active.thread_id), mapping=active.model_dump(mode="json")
        )

    async def get_thread_agent_binding(self, thread_id: str) -> AgentRef | None:
        raw = await self._redis.get(thread_agent_binding_key(thread_id))
        return AgentRef.model_validate_json(raw) if raw else None

    async def set_thread_agent_binding(
        self,
        *,
        thread_id: str,
        agent: AgentRef,
    ) -> bool:
        return bool(
            await self._redis.set(
                thread_agent_binding_key(thread_id),
                agent.model_dump_json(),
                nx=True,
            )
        )

    async def clear_active_if_run(self, *, thread_id: str, run_id: str) -> bool:
        deleted = await self._redis.eval(_CLEAR_ACTIVE_IF_RUN, 1, active_run_key(thread_id), run_id)
        return bool(deleted)

    async def enqueue_turn(self, thread_id: str, turn: PendingTurn) -> None:
        await self._redis.rpush(pending_turns_key(thread_id), turn.model_dump_json())

    async def dequeue_turn(self, thread_id: str) -> PendingTurn | None:
        raw = await self._redis.lpop(pending_turns_key(thread_id))
        return PendingTurn.model_validate_json(raw) if raw else None

    async def pending_count(self, thread_id: str) -> int:
        return int(await self._redis.llen(pending_turns_key(thread_id)))

    async def clear_pending_turns(self, thread_id: str) -> None:
        await self._redis.delete(pending_turns_key(thread_id))

    async def set_failed_turn(self, thread_id: str, turn: PendingTurn) -> None:
        await self._redis.set(failed_turn_key(thread_id), turn.model_dump_json())

    async def get_failed_turn(self, thread_id: str) -> PendingTurn | None:
        raw = await self._redis.get(failed_turn_key(thread_id))
        return PendingTurn.model_validate_json(raw) if raw else None

    async def clear_failed_turn(self, thread_id: str) -> None:
        await self._redis.delete(failed_turn_key(thread_id))

    async def get_queue_status(self, thread_id: str) -> str:
        value = await self._redis.get(queue_status_key(thread_id))
        return (value.decode() if isinstance(value, bytes) else str(value)) if value else "idle"

    async def set_queue_status(self, thread_id: str, status: str) -> None:
        await self._redis.set(queue_status_key(thread_id), status)

    async def delete_thread(self, thread_id: str) -> None:
        """Remove Redis-side state for a conversation thread."""
        await self._redis.delete(
            active_run_key(thread_id),
            pending_turns_key(thread_id),
            queue_status_key(thread_id),
            failed_turn_key(thread_id),
            thread_agent_binding_key(thread_id),
            thread_start_lock_key(thread_id),
        )

    async def send_command(self, owner_id: str, command: SteeringCommand) -> str:
        value = await self._redis.xadd(
            worker_commands_key(owner_id),
            {"command": command.model_dump_json()},
            maxlen=10_000,
            approximate=True,
        )
        return str(value)

    async def enqueue_run_request(self, request: RunDispatchRequest) -> str:
        value = await self._redis.xadd(
            RUN_REQUESTS_STREAM_KEY,
            {"request": request.model_dump_json()},
            maxlen=100_000,
            approximate=True,
        )
        return str(value)

    async def ensure_run_consumer_group(self) -> None:
        try:
            await self._redis.xgroup_create(
                RUN_REQUESTS_STREAM_KEY,
                RUN_REQUESTS_GROUP,
                id="0-0",
                mkstream=True,
            )
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def read_run_requests(
        self, *, consumer: str, block_ms: int
    ) -> list[tuple[str, RunDispatchRequest]]:
        records = await self._redis.xreadgroup(
            RUN_REQUESTS_GROUP,
            consumer,
            streams={RUN_REQUESTS_STREAM_KEY: ">"},
            count=10,
            block=block_ms,
        )
        result: list[tuple[str, RunDispatchRequest]] = []
        for _, entries in records:
            for stream_id, fields in entries:
                result.append(
                    (str(stream_id), RunDispatchRequest.model_validate_json(fields["request"]))
                )
        return result

    async def claim_expired_run_requests(
        self, *, consumer: str, min_idle_ms: int
    ) -> list[tuple[str, RunDispatchRequest]]:
        claimed = await self._redis.xautoclaim(
            RUN_REQUESTS_STREAM_KEY,
            RUN_REQUESTS_GROUP,
            consumer,
            min_idle_ms,
            "0-0",
            count=10,
        )
        entries = claimed[1]
        return [
            (str(stream_id), RunDispatchRequest.model_validate_json(fields["request"]))
            for stream_id, fields in entries
        ]

    async def ack_run_request(self, stream_id: str) -> None:
        await self._redis.xack(RUN_REQUESTS_STREAM_KEY, RUN_REQUESTS_GROUP, stream_id)

    async def read_commands(
        self, *, owner_id: str, last_id: str, block_ms: int
    ) -> tuple[str, list[SteeringCommand]]:
        records = await self._redis.xread(
            streams={worker_commands_key(owner_id): last_id}, count=100, block=block_ms
        )
        if not records:
            return last_id, []

        cursor = last_id
        commands: list[SteeringCommand] = []
        for _, entries in records:
            for stream_id, fields in entries:
                cursor = str(stream_id)
                commands.append(SteeringCommand.model_validate_json(fields["command"]))
        return cursor, commands

    async def set_worker_heartbeat(self, owner_id: str, ttl_seconds: int) -> None:
        await self._redis.set(worker_heartbeat_key(owner_id), "1", ex=ttl_seconds)

    async def is_worker_alive(self, owner_id: str) -> bool:
        return bool(await self._redis.exists(worker_heartbeat_key(owner_id)))

    @asynccontextmanager
    async def thread_start_lock(
        self,
        *,
        thread_id: str,
        token: str,
        ttl_seconds: int,
        wait_seconds: float = 5.0,
    ) -> AsyncIterator[bool]:
        key = thread_start_lock_key(thread_id)
        deadline = asyncio.get_running_loop().time() + wait_seconds
        acquired = False
        while asyncio.get_running_loop().time() < deadline:
            acquired = bool(await self._redis.set(key, token, nx=True, ex=ttl_seconds))
            if acquired:
                break
            await asyncio.sleep(0.05)
        try:
            yield acquired
        finally:
            if acquired:
                await self._redis.eval(_COMPARE_AND_DELETE, 1, key, token)

    async def update_active_status(self, *, thread_id: str, run_id: str, status: str) -> bool:
        key = active_run_key(thread_id)
        if await self._redis.hget(key, "run_id") != run_id:
            return False
        await self._redis.hset(key, mapping={"status": status})
        return True
