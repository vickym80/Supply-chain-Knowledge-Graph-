"""Background cache warming — pre-fetches top SKU/DC combinations into Redis.

Runs at startup (or on a schedule) to prime the feature cache so that the
first RCA query after deploy doesn't hit Databricks cold.

Top combinations are derived from the ontology's entity nodes; in production
this would query a "top_skus_by_volume" table instead.
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

_TOP_SKUS = ["SKU_1001", "SKU_1002", "SKU_1003", "SKU_2001", "SKU_2045"]
_TOP_DCS  = ["DC_EAST", "DC_WEST", "DC_CENTRAL"]
_WINDOWS  = ["last_7_days", "last_30_days"]
_KPI_FEATURES = [
    "dc_on_hand_units", "inventory_cover_days", "supplier_lead_time_days",
    "inbound_delay_hours", "demand_units", "forecast_error_pct",
]


async def warm_feature_cache(
    limit: int = 50,
    correlation_id: Optional[str] = None,
) -> int:
    """Pre-warm the top SKU/DC/window combinations.

    Returns the number of combinations warmed.
    """
    from rca_agent.databricks_client import fetch_features

    count = 0
    for sku in _TOP_SKUS:
        for dc in _TOP_DCS:
            for window in _WINDOWS:
                if count >= limit:
                    return count
                ctx = {"sku_id": sku, "dc_id": dc}
                try:
                    fetch_features(ctx, _KPI_FEATURES, [], window, correlation_id=correlation_id)
                    count += 1
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Cache warm failed for %s/%s: %s", sku, dc, exc)

    logger.info("Cache warming complete: %d combinations pre-loaded", count)
    return count
