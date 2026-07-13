"""Redis connection pool singleton.

All Redis access in the application goes through this module so there is
a single shared connection pool rather than one-connection-per-request.

Falls back to a no-op in-memory stub when Redis is unavailable (dev / CI).
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Optional

logger = logging.getLogger(__name__)


class _NullRedis:
    """No-op stub satisfying the basic redis.Redis interface."""

    def get(self, key: str) -> None: return None
    def setex(self, key: str, ttl: int, value: Any) -> None: pass
    def delete(self, key: str) -> None: pass
    def lpush(self, key: str, *values: Any) -> int: return 0
    def ltrim(self, key: str, start: int, end: int) -> None: pass
    def lrange(self, key: str, start: int, end: int) -> list: return []
    def expire(self, key: str, ttl: int) -> None: pass
    def ping(self) -> bool: return False
    def pipeline(self) -> "_NullRedis": return self
    def execute(self) -> list: return []

    def set(self, key: str, value: Any, nx: bool = False, ex: Optional[int] = None) -> bool:
        # No-op stub grants every lock — acceptable since single-process /
        # no-Redis deployments have no concurrent replica to guard against.
        return True


@lru_cache(maxsize=1)
def get_redis_client(url: str = "redis://localhost:6379") -> Any:
    """Return a shared redis client (or no-op stub if Redis is down)."""
    try:
        import redis  # type: ignore[import]
        client = redis.from_url(
            url,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
            max_connections=20,
        )
        client.ping()
        logger.info("Redis connected at %s", url)
        return client
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis unavailable (%s) — using null stub", exc)
        return _NullRedis()
