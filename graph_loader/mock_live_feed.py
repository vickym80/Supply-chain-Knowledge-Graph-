"""Incremental mock live-data feed.

Simulates new supply-chain data points landing daily, standing in for a real
Databricks/ERP extract until the client's live credentials are wired in
(see ``rca_agent/databricks_client.py`` for the equivalent on the numeric
feature-vector side).

Unlike ``mock_data_generator.py`` (a full deterministic historical batch,
generated once and written to YAML), this module emits a handful of NEW
instance records anchored to "today": calling ``generate_tick()`` on
different calendar days produces different, non-overlapping record ids, so
a sequence of ticks looks like data actually arriving over time. Calling it
twice on the same day is idempotent (same ids, same values, seeded by the
date) — safe to re-run, and consistent with the MERGE-based upsert semantics
in ``neo4j_loader.py``.

Consumed by ``graph_loader/incremental_sync.py``, which feeds the returned
(nodes, edges) straight into the same idempotent Cypher builders used by the
one-shot ontology load — no new Cypher, no new schema.
"""

from __future__ import annotations

import datetime
import random
from typing import Any, Optional

from .mock_data_generator import (
    INVENTORY_SHORTAGE_FACTORS,
    KPI_ALERT_THRESHOLDS,
    KPI_IDS,
    KPI_VALUE_RANGES,
    SKU_DC_PAIRS,
)


def generate_tick(as_of: Optional[datetime.date] = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate one day's worth of new instance records: (nodes, edges).

    Deterministic per ``as_of`` date (default: today) — the record ids embed
    the date, so re-running on the same day is a no-op upsert while a new
    day always produces new ids that land as new nodes in Neo4j.
    """
    day = as_of or datetime.date.today()
    date_str = day.isoformat()
    rng = random.Random(int(day.strftime("%Y%m%d")))

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    # One new KPI observation per tracked KPI, dated today.
    for kpi_id in KPI_IDS:
        sku_id, dc_id = rng.choice(SKU_DC_PAIRS)
        lo, hi = KPI_VALUE_RANGES[kpi_id]
        value = round(lo + rng.random() * (hi - lo), 4)
        threshold = KPI_ALERT_THRESHOLDS[kpi_id]
        lower_is_better = kpi_id in ("stockout_rate",)
        breached = value > threshold if lower_is_better else value < threshold

        obs_id = f"OBS_LIVE_{date_str}_{kpi_id}"
        nodes.append({
            "id": obs_id,
            "label": "KPIObservation",
            "name": f"KPI Observation {obs_id}",
            "description": f"{kpi_id} observation for {sku_id} at {dc_id} on {date_str}.",
            "kpi_id": kpi_id,
            "sku_id": sku_id,
            "dc_id": dc_id,
            "date": date_str,
            "value": value,
            "threshold_breached": breached,
            "grain": "sku_dc_day",
        })
        edges.append({"source": obs_id, "target": sku_id, "type": "FOR_SKU"})
        edges.append({"source": obs_id, "target": dc_id, "type": "AT_DC"})
        edges.append({"source": obs_id, "target": kpi_id, "type": "OBSERVES_KPI"})

    # One new inventory snapshot, occasionally below safety stock (real evidence).
    sku_id, dc_id = rng.choice(SKU_DC_PAIRS)
    safety_stock = 200 + rng.randrange(5) * 20
    avg_daily_demand = 40 + rng.randrange(6) * 5
    below_safety_stock = rng.random() < 0.2
    if below_safety_stock:
        on_hand = safety_stock - rng.randint(10, 50)
    else:
        on_hand = safety_stock + rng.randint(0, 100)
    cover_days = round(max(on_hand, 0) / avg_daily_demand, 1)

    inv_id = f"INV_LIVE_{date_str}"
    nodes.append({
        "id": inv_id,
        "label": "InventorySnapshot",
        "name": f"Inventory Snapshot {inv_id}",
        "description": f"Inventory position for {sku_id} at {dc_id} on {date_str}.",
        "sku_id": sku_id,
        "dc_id": dc_id,
        "date": date_str,
        "on_hand_units": max(on_hand, 0),
        "safety_stock_units": safety_stock,
        "avg_daily_demand_units": avg_daily_demand,
        "inventory_cover_days": cover_days,
        "is_below_safety_stock": below_safety_stock,
        "grain": "sku_dc_day",
    })
    edges.append({"source": inv_id, "target": sku_id, "type": "FOR_SKU"})
    edges.append({"source": inv_id, "target": dc_id, "type": "AT_DC"})
    if below_safety_stock:
        factor = rng.choice(INVENTORY_SHORTAGE_FACTORS)
        edges.append({
            "source": inv_id,
            "target": factor,
            "type": "EVIDENCES",
            "evidence_type": "inventory_shortage",
            "observed_value": max(on_hand, 0),
            "threshold_value": safety_stock,
            "severity": "high" if on_hand < 0 else "medium",
            "confidence": 0.9,
            "date": date_str,
            "source_table": "gold_inventory_snapshot",
            "source_record_id": inv_id,
        })

    return nodes, edges
