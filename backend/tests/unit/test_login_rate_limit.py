from __future__ import annotations

import pytest

from agent_platform.core.errors import ErrorCode
from agent_platform.security.rate_limit import LoginRateLimiter


class FakePipeline:
    def __init__(self, redis) -> None:
        self.redis = redis
        self.key = ""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    def incr(self, key: str):
        self.key = key
        return self

    def expire(self, key: str, seconds: int, nx: bool = False):
        del key, seconds, nx
        return self

    async def execute(self):
        self.redis.values[self.key] = self.redis.values.get(self.key, 0) + 1
        return [self.redis.values[self.key], True]


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}

    def pipeline(self, transaction: bool = True):
        del transaction
        return FakePipeline(self)

    async def ttl(self, key: str) -> int:
        del key
        return 30

    async def delete(self, key: str) -> None:
        self.values.pop(key, None)


@pytest.mark.asyncio
async def test_login_rate_limiter_blocks_and_can_reset() -> None:
    redis = FakeRedis()
    limiter = LoginRateLimiter(redis=redis, attempts=2, window_seconds=60)

    await limiter.check("127.0.0.1:user")
    await limiter.check("127.0.0.1:user")
    with pytest.raises(Exception) as caught:
        await limiter.check("127.0.0.1:user")
    assert caught.value.code == ErrorCode.RATE_LIMITED

    await limiter.reset("127.0.0.1:user")
    await limiter.check("127.0.0.1:user")
