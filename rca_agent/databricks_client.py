"""Databricks feature client — thin facade over the SQL client + cache + lineage.

In production (DATABRICKS_HOST is configured), queries real Delta tables with
point-in-time correctness.  In development / test, generates deterministic
synthetic data anchored to the real calendar so the pipeline always runs
without external dependencies, while still behaving like a live feed: the
30-day observation window ends "today" and shifts forward every real day,
rather than being a single fixed dataset for all time.

Deterministic synthetic data:
  - Seeded by hash(sku_id, dc_id, feature_id, epoch_day) so a given calendar
    day always produces the same numbers (reproducible tests, stable demos
    within a day) while the window as a whole advances with real time.
  - Uses a realistic range per feature type rather than pure random.

Live-data-source fail behavior (``Settings.feature_data_fail_mode``):
  - "synthetic_fallback" (default): if Databricks is configured but a fetch
    fails, silently degrade to synthetic data — convenient for dev/demo, but
    it can mask a real outage, so production should not use this.
  - "raise": propagate a ``DatabricksUnavailableError`` instead of degrading.
    This is what a live/production deployment (with real Databricks
    credentials) should set, so an outage is visible rather than silently
    replaced with plausible-looking fake numbers.
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import math
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from observability.metrics import FEATURE_FETCH_FALLBACK_TOTAL

from .data_lineage import DataLineageTracker
from .feature_cache import FeatureCache
from .feature_query_builder import build_feature_query, resolve_tables

logger = logging.getLogger(__name__)


class DatabricksUnavailableError(RuntimeError):
    """Raised when Databricks is configured but unreachable and
    ``feature_data_fail_mode="raise"`` — signals a live-data outage rather
    than silently returning synthetic data."""


# ── Synthetic data ranges for known features ─────────────────────────────────

_FEATURE_RANGES: dict[str, tuple[float, float]] = {
    "dc_on_hand_units":             (500.0,   5000.0),
    "inventory_cover_days":         (2.0,     30.0),
    "safety_stock_units":           (100.0,   1000.0),
    "days_of_supply":               (3.0,     45.0),
    "supplier_lead_time_days":      (3.0,     60.0),
    "inbound_delay_hours":          (0.0,     96.0),
    "po_qty_ordered":               (100.0,   10000.0),
    "po_qty_received":              (100.0,   10000.0),
    "demand_units":                 (200.0,   2000.0),
    "forecast_units":               (200.0,   2000.0),
    "forecast_error_pct":           (0.0,     0.40),
    "carrier_capacity_constraint":  (0.0,     1.0),
    "port_congestion":              (0.0,     1.0),
    "quality_rejection":            (0.0,     0.05),
    "supplier_otd":                 (0.70,    1.0),
    "stockout_flag":                (0.0,     1.0),
    "fill_rate":                    (0.80,    1.0),
    # Flag / binary features — must stay in [0, 1] or causal estimation breaks
    "promotion_flag":               (0.0,     1.0),
    "otifd_flag":                   (0.0,     1.0),
    "fill_rate_flag":               (0.0,     1.0),
    "supplier_otd_flag":            (0.0,     1.0),
}

_DEFAULT_RANGE = (0.0, 10.0)
_N_ROWS = 30  # simulate a rolling 30-day window
_EPOCH = datetime.date(2020, 1, 1)


def _epoch_day(d: datetime.date) -> int:
    """Absolute day number since a fixed epoch — the "live clock" that makes
    the synthetic window advance with real time instead of being frozen."""
    return (d - _EPOCH).days


def _synthetic_value(sku_id: str, dc_id: str, feature: str, epoch_day: int) -> float:
    """Deterministic synthetic value seeded by context hash + calendar day.

    Keying on the absolute epoch day (rather than a small fixed 0..N index)
    means a given calendar day always produces the same value, but the
    30-day window returned by ``_synthetic_features`` shifts forward every
    real day — simulating a live source where new data points land daily.
    """
    seed = int(hashlib.sha256(f"{sku_id}:{dc_id}:{feature}:{epoch_day}".encode()).hexdigest(), 16)
    lo, hi = _FEATURE_RANGES.get(feature, _DEFAULT_RANGE)
    unit = (seed % 10000) / 10000.0
    raw = lo + unit * (hi - lo)
    # Apply a mild sinusoidal trend to make time series look realistic
    trend = 0.05 * (hi - lo) * math.sin(2 * math.pi * epoch_day / _N_ROWS)
    return round(max(lo, min(hi, raw + trend)), 4)


def _synthetic_features(
    business_context: Dict[str, str],
    feature_ids: List[str],
    as_of: Optional[datetime.date] = None,
) -> Dict[str, List[float]]:
    """Rolling ``_N_ROWS``-day synthetic panel ending at ``as_of`` (default:
    today). Callers normally omit ``as_of``; tests that need a fixed window
    can pass one explicitly."""
    sku = business_context.get("sku_id", "SKU_DEMO")
    dc = business_context.get("dc_id", "DC_DEMO")
    end_day = _epoch_day(as_of or datetime.date.today())
    start_day = end_day - _N_ROWS + 1
    return {
        feat: [_synthetic_value(sku, dc, feat, d) for d in range(start_day, end_day + 1)]
        for feat in feature_ids
    }


# ── Lazy singletons ───────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _get_cache() -> FeatureCache:
    try:
        return FeatureCache.from_settings()
    except Exception:  # noqa: BLE001
        return FeatureCache()


@lru_cache(maxsize=1)
def _get_lineage() -> DataLineageTracker:
    try:
        return DataLineageTracker.from_settings()
    except Exception:  # noqa: BLE001
        return DataLineageTracker()


def _is_databricks_configured() -> bool:
    try:
        from config.settings import get_settings
        s = get_settings()
        return bool(s.databricks_host and s.databricks_http_path and s.databricks_token)
    except Exception:  # noqa: BLE001
        return False


def fetch_features(
    business_context: Dict[str, str],
    feature_ids: List[str],
    gold_tables: List[str],
    time_window: str,
    as_of_timestamp: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> Dict[str, List[float]]:
    """Fetch feature vectors for the given business context.

    Returns a mapping of feature_id → list of float observations.

    Execution path:
      1. Redis cache hit → return immediately.
      2. Databricks configured → query Delta tables, cache result.
      3. Fallback → deterministic synthetic data (dev / test).
    """
    cache = _get_cache()
    lineage = _get_lineage()

    # Cache lookup
    cached = cache.get(business_context, feature_ids, time_window)
    if cached is not None:
        logger.debug("Feature cache HIT for %s / %s", business_context.get("sku_id"), feature_ids[:3])
        lineage.record_fetch(
            business_context=business_context,
            feature_ids=feature_ids,
            gold_tables=gold_tables,
            sql_queries=[],
            time_window=time_window,
            as_of_timestamp=as_of_timestamp,
            cache_hit=True,
            correlation_id=correlation_id,
        )
        return cached

    sql_queries: list[str] = []

    if _is_databricks_configured():
        try:
            result = _fetch_from_databricks(
                business_context=business_context,
                feature_ids=feature_ids,
                gold_tables=gold_tables,
                time_window=time_window,
                as_of_timestamp=as_of_timestamp,
                sql_queries=sql_queries,
            )
            cache.set(business_context, feature_ids, time_window, result)
            lineage.record_fetch(
                business_context=business_context,
                feature_ids=feature_ids,
                gold_tables=gold_tables,
                sql_queries=sql_queries,
                time_window=time_window,
                as_of_timestamp=as_of_timestamp,
                cache_hit=False,
                row_count=max((len(v) for v in result.values()), default=0),
                correlation_id=correlation_id,
            )
            return result
        except Exception as exc:  # noqa: BLE001
            from config.settings import get_settings
            if get_settings().feature_data_fail_mode == "raise":
                logger.error(
                    "Databricks fetch failed (%s) and feature_data_fail_mode=raise — "
                    "not falling back to synthetic data", exc,
                )
                raise DatabricksUnavailableError(str(exc)) from exc
            logger.warning("Databricks fetch failed (%s) — using synthetic data", exc)
            FEATURE_FETCH_FALLBACK_TOTAL.labels(reason="databricks_error").inc()
    else:
        FEATURE_FETCH_FALLBACK_TOTAL.labels(reason="not_configured").inc()

    # Synthetic fallback — a rolling window ending today, not a fixed dataset
    # (see module docstring): simulates a live feed absent real credentials.
    result = _synthetic_features(business_context, feature_ids)
    lineage.record_fetch(
        business_context=business_context,
        feature_ids=feature_ids,
        gold_tables=[],
        sql_queries=["[synthetic]"],
        time_window=time_window,
        cache_hit=False,
        row_count=_N_ROWS,
        correlation_id=correlation_id,
    )
    return result


def _fetch_from_databricks(
    business_context: Dict[str, str],
    feature_ids: List[str],
    gold_tables: List[str],
    time_window: str,
    as_of_timestamp: Optional[str],
    sql_queries: list[str],
) -> Dict[str, List[float]]:
    from .databricks_sql_client import DatabricksSQLClient
    from config.settings import get_settings
    s = get_settings()

    client = DatabricksSQLClient.from_settings()
    tables = resolve_tables(feature_ids, gold_tables)

    combined: Dict[str, List[float]] = {}
    for table in tables:
        fq = build_feature_query(
            catalog=s.databricks_catalog,
            schema=s.databricks_schema,
            table=table,
            feature_ids=feature_ids,
            business_context=business_context,
            time_window=time_window,
            as_of_timestamp=as_of_timestamp,
        )
        sql_queries.append(fq.sql)
        rows = client.execute(fq.sql, fq.parameters)
        for feat in feature_ids:
            if feat in (rows[0] if rows else {}):
                combined[feat] = [float(row[feat]) for row in rows if row.get(feat) is not None]

    client.close()
    return combined


def fetch_kpi(
    business_context: Dict[str, str],
    kpi_id: str,
    time_window: str,
) -> Tuple[float, float]:
    """Fetch baseline and current KPI values.

    Returns (baseline_value, current_value) as floats.
    """
    data = fetch_features(business_context, [kpi_id], [], time_window)
    values = data.get(kpi_id, [])
    if len(values) < 2:
        return (0.0, 0.0)
    half = len(values) // 2
    baseline = round(sum(values[:half]) / half, 4)
    current = round(sum(values[half:]) / (len(values) - half), 4)
    return baseline, current
