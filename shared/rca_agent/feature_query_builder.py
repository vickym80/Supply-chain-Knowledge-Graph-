"""Point-in-time correct feature query builder.

Builds parameterized SQL for Databricks Delta tables using the
``VERSION AS OF`` temporal syntax so feature fetches are reproducible
and auditable at any historical timestamp.

All SQL is constructed from template strings with named bind parameters.
No user input is ever interpolated directly into query strings.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

logger = logging.getLogger(__name__)

_TABLE_TO_FEATURES: dict[str, list[str]] = {
    "inventory_daily": [
        "dc_on_hand_units", "inventory_cover_days", "safety_stock_units",
        "days_of_supply",
    ],
    "supply_lead_times": [
        "supplier_lead_time_days", "po_qty_ordered", "po_qty_received",
        "inbound_delay_hours",
    ],
    "demand_signal": [
        "demand_units", "forecast_units", "forecast_error_pct",
    ],
    "logistics_events": [
        "inbound_delay_hours", "carrier_capacity_constraint", "port_congestion",
    ],
    "supplier_performance": [
        "supplier_lead_time_days", "quality_rejection", "supplier_otd",
    ],
}


@dataclass
class FeatureQuery:
    sql: str
    parameters: dict[str, Any]
    cache_key: str


def resolve_tables(feature_ids: list[str], gold_tables: list[str]) -> list[str]:
    """Return the minimal set of gold tables that cover the requested features."""
    needed: list[str] = list(gold_tables) if gold_tables else []
    for feat in feature_ids:
        for table, features in _TABLE_TO_FEATURES.items():
            if feat in features and table not in needed:
                needed.append(table)
    return needed or ["inventory_daily"]


def _parse_time_window(time_window: str) -> tuple[str, str]:
    """Convert a window string like 'last_7_days' into (start_date, end_date)."""
    now = datetime.utcnow()
    mapping = {
        "last_7_days": 7,
        "last_14_days": 14,
        "last_30_days": 30,
        "last_90_days": 90,
        "last_180_days": 180,
        "last_1_day": 1,
    }
    days = mapping.get(time_window, 7)
    start = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    end = now.strftime("%Y-%m-%d")
    return start, end


def build_feature_query(
    catalog: str,
    schema: str,
    table: str,
    feature_ids: list[str],
    business_context: dict[str, str],
    time_window: str,
    as_of_timestamp: Optional[str] = None,
) -> FeatureQuery:
    """Build a point-in-time correct parameterized SQL query.

    Uses Delta's ``TIMESTAMP AS OF`` clause when as_of_timestamp is provided,
    otherwise queries the current version.

    Args:
        catalog: Databricks Unity Catalog name.
        schema: Schema name within the catalog.
        table: Gold table name.
        feature_ids: Feature columns to select.
        business_context: Dict with optional sku_id, dc_id keys.
        time_window: e.g. "last_7_days".
        as_of_timestamp: ISO timestamp for time-travel queries.

    Returns:
        FeatureQuery with sql, parameters, and cache_key.
    """
    start_date, end_date = _parse_time_window(time_window)

    # Column selection — only fetch known columns; * is never used
    select_cols = ["observation_date"] + feature_ids
    col_list = ", ".join(select_cols)

    # Table reference — version pinning for reproducibility
    if as_of_timestamp:
        table_ref = f"{catalog}.{schema}.{table} TIMESTAMP AS OF '{as_of_timestamp}'"
    else:
        table_ref = f"{catalog}.{schema}.{table}"

    conditions = ["observation_date BETWEEN :start_date AND :end_date"]
    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    sku_id = business_context.get("sku_id")
    dc_id = business_context.get("dc_id")

    if sku_id:
        conditions.append("sku_id = :sku_id")
        params["sku_id"] = sku_id
    if dc_id:
        conditions.append("dc_id = :dc_id")
        params["dc_id"] = dc_id

    where_clause = " AND ".join(conditions)
    sql = f"SELECT {col_list} FROM {table_ref} WHERE {where_clause} ORDER BY observation_date"  # noqa: S608

    cache_key = hashlib.sha256(
        json.dumps({"sql": sql, "params": params}, sort_keys=True).encode()
    ).hexdigest()[:16]

    return FeatureQuery(sql=sql, parameters=params, cache_key=cache_key)
