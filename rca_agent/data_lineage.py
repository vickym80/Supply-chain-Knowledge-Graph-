"""Data lineage tracker — records which SQL queries produced which features.

Every feature fetch emits a lineage record that can be queried to:
  - Reconstruct the exact SQL used to produce a given RCA result
  - Audit the time window and AS OF version of the data
  - Satisfy regulatory traceability requirements

Records are stored as structured JSON logs (structlog if available,
stdlib logging otherwise) AND optionally in Redis as a ring buffer
(last 1000 records, 24-hour TTL).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)


def _emit_structured(record: dict[str, Any]) -> None:
    """Emit a lineage record using structlog if available, else stdlib."""
    try:
        import structlog  # type: ignore[import]
        bound = structlog.get_logger("data_lineage")
        bound.info("feature_fetch", **record)
    except ImportError:
        logger.info("DATA_LINEAGE %s", json.dumps(record))


class DataLineageTracker:
    """Records the provenance of every feature fetch."""

    _REDIS_KEY = "data_lineage:records"
    _REDIS_TTL = 86400  # 24 hours
    _MAX_RECORDS = 1000

    def __init__(self, redis_url: Optional[str] = None) -> None:
        self._redis: Any = None
        if redis_url:
            self._redis = self._connect_redis(redis_url)

    def _connect_redis(self, url: str) -> Any:
        try:
            import redis  # type: ignore[import]
            client = redis.from_url(url, socket_connect_timeout=2, decode_responses=True)
            client.ping()
            return client
        except Exception as exc:  # noqa: BLE001
            logger.debug("Lineage Redis unavailable: %s", exc)
            return None

    def record_fetch(
        self,
        *,
        business_context: dict[str, str],
        feature_ids: list[str],
        gold_tables: list[str],
        sql_queries: list[str],
        time_window: str,
        as_of_timestamp: Optional[str] = None,
        cache_hit: bool = False,
        row_count: int = 0,
        correlation_id: Optional[str] = None,
    ) -> str:
        """Record a feature fetch and return the lineage record ID."""
        record_id = str(uuid.uuid4())
        record: dict[str, Any] = {
            "lineage_id": record_id,
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            "correlation_id": correlation_id,
            "sku_id": business_context.get("sku_id"),
            "dc_id": business_context.get("dc_id"),
            "feature_ids": feature_ids,
            "gold_tables": gold_tables,
            "sql_queries": sql_queries,
            "time_window": time_window,
            "as_of_timestamp": as_of_timestamp,
            "cache_hit": cache_hit,
            "row_count": row_count,
        }

        _emit_structured(record)

        if self._redis is not None:
            try:
                serialized = json.dumps(record)
                self._redis.lpush(self._REDIS_KEY, serialized)
                self._redis.ltrim(self._REDIS_KEY, 0, self._MAX_RECORDS - 1)
                self._redis.expire(self._REDIS_KEY, self._REDIS_TTL)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Lineage Redis write failed: %s", exc)

        return record_id

    def get_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve the most recent lineage records from Redis."""
        if self._redis is None:
            return []
        try:
            raw_records = self._redis.lrange(self._REDIS_KEY, 0, limit - 1)
            return [json.loads(r) for r in raw_records if r]
        except Exception:  # noqa: BLE001
            return []

    @classmethod
    def from_settings(cls) -> "DataLineageTracker":
        from config.settings import get_settings
        s = get_settings()
        return cls(redis_url=s.redis_url)
