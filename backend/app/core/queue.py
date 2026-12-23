"""Redis compartilhado e fila de jobs (ARQ). Ver design D2."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Protocol

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from redis.asyncio import Redis

from app.core.config import get_settings

AI_ERROR_FLAG = "health:ai_error"


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url, decode_responses=True)


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


class JobQueue(Protocol):
    async def enqueue(self, function: str, *args: Any) -> None: ...


class ArqQueue:
    def __init__(self) -> None:
        self._pool: ArqRedis | None = None

    async def enqueue(self, function: str, *args: Any) -> None:
        if self._pool is None:
            self._pool = await create_pool(redis_settings())
        await self._pool.enqueue_job(function, *args)


_queue = ArqQueue()


def get_queue() -> JobQueue:
    return _queue
