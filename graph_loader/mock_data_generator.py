"""Deterministic mock business-instance data generator.

Produces exactly 100 entries per Milestone-2 instance label (`Customer`,
`PurchaseOrder`, `InventorySnapshot`, `DemandForecastSnapshot`, `Shipment`,
`KPIObservation`), linked to the existing core ontology (SKU/DistributionCenter/
Supplier/CausalDriver/IntermediateFactor/KPI) so RCA-style questions about
OOS/stockout, OTIF, RLT, forecast bias, and inventory shortage have concrete,
dated evidence to retrieve.

Fully deterministic: seeded with a fixed RNG and a fixed date window, so
re-running this generator produces byte-identical YAML — required for the
idempotent-load guarantee to extend to the mock data too.

Run as `python -m graph_loader.mock_data_generator` to (re)write
`ontology/mock_data/instance_nodes.yaml` and `instance_edges.yaml`.
"""

from __future__ import annotations

import datetime
import random
import sys
from pathlib import Path
from typing import Any

import yaml

SEED = 20260601
ENTRIES_PER_LABEL = 100
WINDOW_START = datetime.date(2026, 5, 1)
WINDOW_DAYS = 61  # through 2026-06-30

# SKU / DC / Supplier combinations that are consistent with the existing
# SUPPLIED_BY / STORED_AT / SHIPS_TO edges in ontology/edges.yaml — mock
# data never invents a business relationship the core ontology doesn't
# already assert.
SKU_DC_PAIRS = [("SKU_1001", "DC_EAST"), ("SKU_1001", "DC_WEST"), ("SKU_1002", "DC_EAST")]
PO_SUPPLIER_DC_PAIRS = [("Supplier_A", "DC_EAST"), ("Supplier_A", "DC_WEST"), ("Supplier_C", "DC_EAST")]

CUSTOMER_REGIONS = ["East", "West", "Central", "South"]
CUSTOMER_CHANNELS = ["Retail", "Ecommerce", "Wholesale"]
CUSTOMER_TIERS = ["Gold", "Silver", "Bronze"]

# delay_reason values double as the exact CausalDriver id they evidence.
PO_DELAY_DRIVERS = [
    "supplier_lead_time_delay",
    "port_congestion",
    "customs_delay",
    "carrier_capacity_constraint",
    "component_shortage",
]
INVENTORY_SHORTAGE_FACTORS = ["low_dc_inventory", "low_inventory_cover", "inventory_depletion"]
FORECAST_DRIVERS = ["forecast_error", "demand_spike", "promotion_execution_failure"]

KPI_IDS = ["stockout_rate", "fill_rate", "otifd", "days_of_supply", "perfect_order_rate", "supplier_otd"]
KPI_VALUE_RANGES = {
    "stockout_rate": (0.01, 0.15),
    "fill_rate": (0.85, 0.99),
    "otifd": (0.82, 0.98),
    "days_of_supply": (5.0, 30.0),
    "perfect_order_rate": (0.80, 0.96),
    "supplier_otd": (0.78, 0.97),
}
KPI_ALERT_THRESHOLDS = {
    "stockout_rate": 0.05,
    "fill_rate": 0.92,
    "otifd": 0.90,
    "days_of_supply": 7.0,
    "perfect_order_rate": 0.85,
    "supplier_otd": 0.85,
}


def _date_str(day_offset: int) -> str:
    return (WINDOW_START + datetime.timedelta(days=day_offset % WINDOW_DAYS)).isoformat()


def generate_customers(rng: random.Random) -> list[dict[str, Any]]:
    customers = []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        region = CUSTOMER_REGIONS[i % len(CUSTOMER_REGIONS)]
        channel = CUSTOMER_CHANNELS[i % len(CUSTOMER_CHANNELS)]
        tier = CUSTOMER_TIERS[rng.randrange(len(CUSTOMER_TIERS))]
        customers.append({
            "id": f"CUST_{i:04d}",
            "label": "Customer",
            "name": f"Customer {i:04d}",
            "description": f"{tier}-tier {channel.lower()} customer in the {region} region.",
            "region": region,
            "channel": channel,
            "tier": tier,
        })
    return customers


def generate_purchase_orders(rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (nodes, evidence_edges)."""
    nodes, edges = [], []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        supplier_id, dc_id = PO_SUPPLIER_DC_PAIRS[i % len(PO_SUPPLIER_DC_PAIRS)]
        sku_id = "SKU_1001"
        order_offset = i % (WINDOW_DAYS - 10)
        planned_lead_time = 5 + (i % 4)
        promised_offset = order_offset + planned_lead_time

        # Every 5th PO is meaningfully delayed (>=4 days) — real evidence.
        if i % 5 == 0:
            delay_days = 4 + (i % 10)
            driver = PO_DELAY_DRIVERS[(i // 5) % len(PO_DELAY_DRIVERS)]
            status = "delayed"
        elif i % 3 == 0:
            delay_days = rng.randint(1, 3)
            driver = None
            status = "delivered_late"
        else:
            delay_days = 0
            driver = None
            status = "delivered"

        actual_offset = promised_offset + delay_days
        quantity_ordered = 500 + (i % 20) * 25
        quantity_received = quantity_ordered if delay_days == 0 else quantity_ordered - (i % 15)

        po_id = f"PO_{i:04d}"
        nodes.append({
            "id": po_id,
            "label": "PurchaseOrder",
            "name": f"Purchase Order {po_id}",
            "description": f"PO for {sku_id} from {supplier_id} to {dc_id}.",
            "sku_id": sku_id,
            "supplier_id": supplier_id,
            "dc_id": dc_id,
            "order_date": _date_str(order_offset),
            "promised_arrival_date": _date_str(promised_offset),
            "actual_arrival_date": _date_str(actual_offset),
            "quantity_ordered": quantity_ordered,
            "quantity_received": quantity_received,
            "lead_time_days_planned": planned_lead_time,
            "lead_time_days_actual": planned_lead_time + delay_days,
            "delay_days": delay_days,
            "status": status,
        })
        if driver:
            edges.append({
                "source": po_id,
                "target": driver,
                "type": "EVIDENCES",
                "evidence_type": "supplier_delay",
                "observed_value": delay_days,
                "threshold_value": 4,
                "severity": "high" if delay_days >= 7 else "medium",
                "confidence": 0.85,
                "date": _date_str(actual_offset),
                "source_table": "gold_purchase_order_fulfillment",
                "source_record_id": po_id,
            })
    return nodes, edges


def generate_inventory_snapshots(rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nodes, edges = [], []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        sku_id, dc_id = SKU_DC_PAIRS[i % len(SKU_DC_PAIRS)]
        date_offset = i % WINDOW_DAYS
        safety_stock = 200 + (i % 5) * 20
        avg_daily_demand = 40 + (i % 6) * 5

        below_safety_stock = i % 5 == 0
        if below_safety_stock:
            on_hand = safety_stock - (10 + i % 40)
            factor = INVENTORY_SHORTAGE_FACTORS[(i // 5) % len(INVENTORY_SHORTAGE_FACTORS)]
        else:
            on_hand = safety_stock + (i % 100)
            factor = None
        cover_days = round(max(on_hand, 0) / avg_daily_demand, 1)

        snap_id = f"INV_{i:04d}"
        nodes.append({
            "id": snap_id,
            "label": "InventorySnapshot",
            "name": f"Inventory Snapshot {snap_id}",
            "description": f"Inventory position for {sku_id} at {dc_id} on {_date_str(date_offset)}.",
            "sku_id": sku_id,
            "dc_id": dc_id,
            "date": _date_str(date_offset),
            "on_hand_units": max(on_hand, 0),
            "safety_stock_units": safety_stock,
            "avg_daily_demand_units": avg_daily_demand,
            "inventory_cover_days": cover_days,
            "is_below_safety_stock": below_safety_stock,
            "grain": "sku_dc_day",
        })
        if factor:
            edges.append({
                "source": snap_id,
                "target": factor,
                "type": "EVIDENCES",
                "evidence_type": "inventory_shortage",
                "observed_value": max(on_hand, 0),
                "threshold_value": safety_stock,
                "severity": "high" if on_hand < 0 else "medium",
                "confidence": 0.9,
                "date": _date_str(date_offset),
                "source_table": "gold_inventory_snapshot",
                "source_record_id": snap_id,
            })
    return nodes, edges


def generate_demand_forecast_snapshots(rng: random.Random) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nodes, edges = [], []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        sku_id, dc_id = SKU_DC_PAIRS[i % len(SKU_DC_PAIRS)]
        date_offset = i % WINDOW_DAYS
        forecast_units = 400 + (i % 8) * 15
        promotion_flag = i % 7 == 0

        if i % 6 == 0:
            actual_demand = int(forecast_units * (1.35 if promotion_flag else 1.25))
            driver = "demand_spike" if not promotion_flag else "promotion_execution_failure"
        elif i % 4 == 0:
            actual_demand = int(forecast_units * 0.7)
            driver = "forecast_error"
        else:
            actual_demand = forecast_units + (i % 21) - 10
            driver = None

        error_pct = round((actual_demand - forecast_units) / forecast_units * 100, 1)
        bias_direction = "over" if error_pct < -5 else ("under" if error_pct > 5 else "none")

        fcst_id = f"FCST_{i:04d}"
        nodes.append({
            "id": fcst_id,
            "label": "DemandForecastSnapshot",
            "name": f"Demand Forecast Snapshot {fcst_id}",
            "description": f"Forecast vs. actual demand for {sku_id} at {dc_id} on {_date_str(date_offset)}.",
            "sku_id": sku_id,
            "dc_id": dc_id,
            "date": _date_str(date_offset),
            "forecast_units": forecast_units,
            "actual_demand_units": actual_demand,
            "forecast_error_pct": error_pct,
            "bias_direction": bias_direction,
            "promotion_flag": promotion_flag,
            "grain": "sku_dc_day",
        })
        if driver:
            edges.append({
                "source": fcst_id,
                "target": driver,
                "type": "EVIDENCES",
                "evidence_type": "forecast_bias",
                "observed_value": error_pct,
                "threshold_value": 15.0,
                "severity": "high" if abs(error_pct) > 25 else "medium",
                "confidence": 0.8,
                "date": _date_str(date_offset),
                "source_table": "gold_demand_kpi_daily",
                "source_record_id": fcst_id,
            })
    return nodes, edges


def generate_shipments(rng: random.Random, customer_ids: list[str]) -> list[dict[str, Any]]:
    nodes = []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        sku_id, dc_id = SKU_DC_PAIRS[i % len(SKU_DC_PAIRS)]
        customer_id = customer_ids[i % len(customer_ids)]
        order_offset = i % (WINDOW_DAYS - 5)
        promised_offset = order_offset + 2
        late = i % 6 == 0
        actual_offset = promised_offset + (3 if late else 0)
        quantity_ordered = 50 + (i % 10) * 5
        short_shipped = i % 9 == 0
        quantity_shipped = quantity_ordered - (5 if short_shipped else 0)

        ship_id = f"SHIP_{i:04d}"
        nodes.append({
            "id": ship_id,
            "label": "Shipment",
            "name": f"Shipment {ship_id}",
            "description": f"Shipment of {sku_id} from {dc_id} to {customer_id}.",
            "sku_id": sku_id,
            "dc_id": dc_id,
            "customer_id": customer_id,
            "order_date": _date_str(order_offset),
            "promised_delivery_date": _date_str(promised_offset),
            "actual_delivery_date": _date_str(actual_offset),
            "quantity_ordered": quantity_ordered,
            "quantity_shipped": quantity_shipped,
            "otif_flag": not late and not short_shipped,
            "perfect_order_flag": not late and not short_shipped,
            "grain": "order_line_day",
        })
    return nodes


def generate_kpi_observations(rng: random.Random) -> list[dict[str, Any]]:
    nodes = []
    for i in range(1, ENTRIES_PER_LABEL + 1):
        kpi_id = KPI_IDS[i % len(KPI_IDS)]
        sku_id, dc_id = SKU_DC_PAIRS[i % len(SKU_DC_PAIRS)]
        date_offset = i % WINDOW_DAYS
        lo, hi = KPI_VALUE_RANGES[kpi_id]
        value = round(lo + rng.random() * (hi - lo), 4)
        threshold = KPI_ALERT_THRESHOLDS[kpi_id]
        lower_is_better = kpi_id in ("stockout_rate",)
        breached = value > threshold if lower_is_better else value < threshold

        obs_id = f"OBS_{i:04d}"
        nodes.append({
            "id": obs_id,
            "label": "KPIObservation",
            "name": f"KPI Observation {obs_id}",
            "description": f"{kpi_id} observation for {sku_id} at {dc_id} on {_date_str(date_offset)}.",
            "kpi_id": kpi_id,
            "sku_id": sku_id,
            "dc_id": dc_id,
            "date": _date_str(date_offset),
            "value": value,
            "threshold_breached": breached,
            "grain": "sku_dc_day",
        })
    return nodes


def _structural_edges(
    records: list[dict[str, Any]],
    *,
    sku_key: str = "sku_id",
    dc_key: str = "dc_id",
    supplier_key: str | None = None,
    customer_key: str | None = None,
    kpi_key: str | None = None,
) -> list[dict[str, Any]]:
    edges = []
    for record in records:
        record_id = record["id"]
        if record.get(sku_key):
            edges.append({"source": record_id, "target": record[sku_key], "type": "FOR_SKU"})
        if record.get(dc_key):
            edges.append({"source": record_id, "target": record[dc_key], "type": "AT_DC"})
        if supplier_key and record.get(supplier_key):
            edges.append({"source": record_id, "target": record[supplier_key], "type": "FROM_SUPPLIER"})
        if customer_key and record.get(customer_key):
            edges.append({"source": record_id, "target": record[customer_key], "type": "TO_CUSTOMER"})
        if kpi_key and record.get(kpi_key):
            edges.append({"source": record_id, "target": record[kpi_key], "type": "OBSERVES_KPI"})
    return edges


def generate_mock_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(SEED)

    customers = generate_customers(rng)
    purchase_orders, po_evidence = generate_purchase_orders(rng)
    inventory_snapshots, inv_evidence = generate_inventory_snapshots(rng)
    demand_forecasts, fcst_evidence = generate_demand_forecast_snapshots(rng)
    shipments = generate_shipments(rng, [c["id"] for c in customers])
    kpi_observations = generate_kpi_observations(rng)

    nodes = (
        customers + purchase_orders + inventory_snapshots
        + demand_forecasts + shipments + kpi_observations
    )

    edges = (
        po_evidence + inv_evidence + fcst_evidence
        + _structural_edges(purchase_orders, supplier_key="supplier_id")
        + _structural_edges(inventory_snapshots)
        + _structural_edges(demand_forecasts)
        + _structural_edges(shipments, customer_key="customer_id")
        + _structural_edges(kpi_observations, sku_key="sku_id", dc_key="dc_id", kpi_key="kpi_id")
    )
    return nodes, edges


def main() -> int:
    base_dir = Path(__file__).resolve().parent.parent
    mock_data_dir = base_dir / "ontology" / "mock_data"
    mock_data_dir.mkdir(parents=True, exist_ok=True)

    nodes, edges = generate_mock_data()

    (mock_data_dir / "instance_nodes.yaml").write_text(
        "---\n# Mock business instance data — generated by\n"
        "# `python -m graph_loader.mock_data_generator`. Do not hand-edit;\n"
        "# regenerate instead so the file stays reproducible.\n"
        + yaml.dump(nodes, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    (mock_data_dir / "instance_edges.yaml").write_text(
        "---\n# Mock business instance relationships — generated by\n"
        "# `python -m graph_loader.mock_data_generator`. Do not hand-edit;\n"
        "# regenerate instead so the file stays reproducible.\n"
        + yaml.dump(edges, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    print(f"Generated {len(nodes)} mock nodes and {len(edges)} mock edges in {mock_data_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
