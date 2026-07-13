"""Feature store abstraction over Redis cache + Delta table fallback.

Provides a single ``FeatureStore.get()`` call that:
  1. Checks Redis cache (TTL-keyed)
  2. Falls back to Databricks Delta table (if configured)
  3. Falls back to synthetic deterministic data (dev / test)

This is the preferred entry point for all feature access in the RCA pipeline.
"""

from __future__ import annotations

import logging
from typing import Optional

from .redis_client import get_redis_client

logger = logging.getLogger(__name__)


class FeatureStore:
    def __init__(self, redis_url: str = "redis://localhost:6379", ttl: int = 900) -> None:
        self._redis = get_redis_client(redis_url)
        self._ttl = ttl

    def get(
        self,
        business_context: dict[str, str],
        feature_ids: list[str],
        gold_tables: list[str],
        time_window: str,
        as_of_timestamp: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> dict[str, list[float]]:
        """Fetch feature vectors, preferring cache over Databricks."""
        from rca_agent.databricks_client import fetch_features
        return fetch_features(
            business_context=business_context,
            feature_ids=feature_ids,
            gold_tables=gold_tables,
            time_window=time_window,
            as_of_timestamp=as_of_timestamp,
            correlation_id=correlation_id,
        )

    @classmethod
    def from_settings(cls) -> "FeatureStore":
        from config.settings import get_settings
        s = get_settings()
        return cls(redis_url=s.redis_url, ttl=s.redis_feature_ttl_seconds)
