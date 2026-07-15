from __future__ import annotations

import hashlib

from redis.asyncio import Redis

from agent_platform.core.errors import AgentPlatformError, ErrorCode


class LoginRateLimiter:
    """Redis-backed fixed-window limiter shared by every API worker."""

    def __init__(
        self,
        *,
        redis: Redis,
        attempts: int,
        window_seconds: int,
    ) -> None:
        self._redis = redis
        self._attempts = attempts
        self._window_seconds = window_seconds

    @staticmethod
    def _key(identifier: str) -> str:
        digest = hashlib.sha256(identifier.casefold().encode()).hexdigest()
        return f"agent:security:login-rate:{digest}"

    async def check(self, identifier: str) -> None:
        key = self._key(identifier)
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, self._window_seconds, nx=True)
            count, _ = await pipeline.execute()
        if int(count) > self._attempts:
            ttl = max(int(await self._redis.ttl(key)), 1)
            raise AgentPlatformError(
                "Too many authentication attempts",
                code=ErrorCode.RATE_LIMITED,
                status_code=429,
                details={"retry_after_seconds": ttl},
            )

    async def reset(self, identifier: str) -> None:
        await self._redis.delete(self._key(identifier))
