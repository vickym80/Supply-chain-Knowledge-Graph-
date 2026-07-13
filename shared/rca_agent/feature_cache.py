"""Redis-backed feature cache with 15-minute TTL.

Cache key schema:
    feature:{sku_id}:{dc_id}:{time_window_hash}:{feature_hash}

Where feature_hash is the SHA-256 prefix of the sorted feature list so
requests for different feature subsets are cached independently.

Falls back to a no-op in-memory store when Redis is unavailable.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

_DEFAULT_TTL = 900  # 15 minutes


class _NullCache:
    """No-op fallback when Redis is not available."""

    def get(self, key: str) -> None:
        return None

    def set(self, key: str, value: Any, ttl: int = _DEFAULT_TTL) -> None:
        pass

    def delete(self, key: str) -> None:
        pass


class FeatureCache:
    """Redis-backed cache for feature query results."""

    def __init__(self, redis_url: str = "redis://localhost:6379", ttl_seconds: int = _DEFAULT_TTL) -> None:
        self._ttl = ttl_seconds
        self._backend: Any = self._connect(redis_url)

    def _connect(self, url: str) -> Any:
        try:
            import redis  # type: ignore[import]
            client = redis.from_url(url, socket_connect_timeout=2, decode_responses=True)
            client.ping()
            logger.info("Feature cache connected to Redis at %s", url)
            return client
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis unavailable (%s) — feature cache disabled", exc)
            return _NullCache()

    @staticmethod
    def _build_key(
        business_context: dict[str, str],
        feature_ids: list[str],
        time_window: str,
    ) -> str:
        sku = business_context.get("sku_id", "ALL")
        dc = business_context.get("dc_id", "ALL")
        feat_hash = hashlib.sha256(
            json.dumps(sorted(feature_ids)).encode()
        ).hexdigest()[:12]
        tw_hash = hashlib.sha256(time_window.encode()).hexdigest()[:8]
        return f"feature:{sku}:{dc}:{tw_hash}:{feat_hash}"

    def get(
        self,
        business_context: dict[str, str],
        feature_ids: list[str],
        time_window: str,
    ) -> Optional[dict[str, list[float]]]:
        key = self._build_key(business_context, feature_ids, time_window)
        raw = self._backend.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None

    def set(
        self,
        business_context: dict[str, str],
        feature_ids: list[str],
        time_window: str,
        data: dict[str, list[float]],
    ) -> None:
        key = self._build_key(business_context, feature_ids, time_window)
        try:
            if hasattr(self._backend, "setex"):
                self._backend.setex(key, self._ttl, json.dumps(data))
            else:
                self._backend.set(key, data, self._ttl)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Feature cache write failed: %s", exc)

    def invalidate(
        self,
        business_context: dict[str, str],
        feature_ids: list[str],
        time_window: str,
    ) -> None:
        key = self._build_key(business_context, feature_ids, time_window)
        self._backend.delete(key)

    @classmethod
    def from_settings(cls) -> "FeatureCache":
        from config.settings import get_settings
        s = get_settings()
        return cls(redis_url=s.redis_url, ttl_seconds=s.redis_feature_ttl_seconds)
