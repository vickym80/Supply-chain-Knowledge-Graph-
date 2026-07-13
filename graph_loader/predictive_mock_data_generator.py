"""Deterministic mock data generator for `ForecastProjection` nodes — genuine
forward-dated forecasts (an `as_of_date` -> `target_date` N days out), distinct
from `DemandForecastSnapshot`'s same-day forecast-vs-actual comparison.

Deliberately isolated from `graph_loader.mock_data_generator`: that module's
`generate_mock_data()` output is asserted to be exactly 6 labels by
`tests/unit/test_mock_data_generator.py::test_generate_mock_data_produces_exactly_100_per_label`.
Adding a 7th label there would break that test. This generator writes its
own separate YAML files instead, invisible to `generate_cypher.py`/
`validate_graph.py` (both hardcoded to the literal `instance_nodes.yaml`/
`instance_edges.yaml` filenames) — that isolation is deliberate.

Note: unlike `mock_data_generator.py` (fully deterministic, fixed date
window), `as_of_date` here is anchored to real "today" on purpose — a
forward-dated forecast has to be relative to whenever it's generated, the
same reasoning `rca_agent/databricks_client.py::_synthetic_features` already
uses for its rolling window. Re-running this on a different calendar day
will produce different `as_of_date`/`target_date` values (by design); node
ids and the underlying seeded values stay stable within a day.

Run as `python -m graph_loader.predictive_mock_data_generator` to (re)write
`ontology/mock_data/forecast_projection_nodes.yaml` and `_edges.yaml`.
"""

from __future__ import annotations

import datetime
import hashlib
from pathlib import Path
from typing import Any

import yaml

from .mock_data_generator import SKU_DC_PAIRS

# (driver_id, metric, baseline_low, baseline_high) — driver ids and metric
# names confirmed against ontology/nodes.yaml and rca_agent/databricks_client.py's
# _FEATURE_RANGES for naming consistency with the rest of the causal pipeline.
DRIVERS: list[tuple[str, str, float, float]] = [
    ("forecast_error", "forecast_error_pct", 0.05, 0.35),
    ("low_dc_inventory", "dc_on_hand_units", 1500.0, 3500.0),
    ("demand_spike", "demand_units", 600.0, 1400.0),
    ("supplier_lead_time_delay", "supplier_lead_time_days", 15.0, 45.0),
]

HORIZONS_DAYS = [7, 14]


def _seeded_unit(sku_id: str, dc_id: str, driver_id: str, horizon_days: int, salt: str) -> float:
    """Deterministic pseudo-random unit value in [0, 1), matching the
    SHA-256-seeding style already used for synthetic data elsewhere in this
    project (rca_agent/databricks_client.py::_synthetic_value)."""
    key = f"{sku_id}:{dc_id}:{driver_id}:{horizon_days}:{salt}"
    seed = int(hashlib.sha256(key.encode()).hexdigest(), 16)
    return (seed % 10_000) / 10_000.0


def generate_forecast_projections(
    as_of: datetime.date | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate ForecastProjection nodes + structural edges for every
    (sku_id, dc_id) x driver x horizon combination."""
    today = as_of or datetime.date.today()
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    for sku_id, dc_id in SKU_DC_PAIRS:
        for driver_id, metric, lo, hi in DRIVERS:
            for horizon_days in HORIZONS_DAYS:
                baseline_value = round(
                    lo + _seeded_unit(sku_id, dc_id, driver_id, horizon_days, "baseline") * (hi - lo), 4
                )
                # Deterministic directional trend, not just noise — some
                # combinations trend up, some down, some flat, like a real
                # forecast would (never claims more precision than that).
                trend_unit = _seeded_unit(sku_id, dc_id, driver_id, horizon_days, "trend")
                pct_move = (trend_unit - 0.5) * 0.4  # -20%..+20% of baseline over the horizon
                projected_value = round(baseline_value * (1 + pct_move), 4)
                projected_delta = round(projected_value - baseline_value, 4)
                projected_delta_pct = round(pct_move * 100, 2)
                band = round(abs(projected_delta) * 0.25, 4)

                target_date = today + datetime.timedelta(days=horizon_days)
                fp_id = f"FCSTPROJ_{sku_id}_{dc_id}_{driver_id}_{horizon_days}D"

                nodes.append({
                    "id": fp_id,
                    "label": "ForecastProjection",
                    "name": f"Forecast Projection: {driver_id} for {sku_id} at {dc_id} (+{horizon_days}d)",
                    "description": (
                        f"Forward-looking projection of {metric} for {sku_id} at {dc_id}, "
                        f"made as of {today.isoformat()} for {target_date.isoformat()} "
                        f"({horizon_days} days out)."
                    ),
                    "sku_id": sku_id,
                    "dc_id": dc_id,
                    "driver_id": driver_id,
                    "as_of_date": today.isoformat(),
                    "target_date": target_date.isoformat(),
                    "horizon_days": horizon_days,
                    "metric": metric,
                    "baseline_value": baseline_value,
                    "projected_value": projected_value,
                    "projected_delta": projected_delta,
                    "projected_delta_pct": projected_delta_pct,
                    "confidence_low": round(projected_value - band, 4),
                    "confidence_high": round(projected_value + band, 4),
                    "forecast_method": "naive_trend_projection",
                    "grain": "sku_dc_driver_horizon",
                })
                edges.append({"source": fp_id, "target": sku_id, "type": "FOR_SKU"})
                edges.append({"source": fp_id, "target": dc_id, "type": "AT_DC"})
                edges.append({"source": fp_id, "target": driver_id, "type": "FOR_DRIVER"})

    return nodes, edges


def main() -> int:
    base_dir = Path(__file__).resolve().parent.parent
    mock_data_dir = base_dir / "ontology" / "mock_data"
    mock_data_dir.mkdir(parents=True, exist_ok=True)

    nodes, edges = generate_forecast_projections()

    (mock_data_dir / "forecast_projection_nodes.yaml").write_text(
        "---\n# Forward-dated forecast projection mock data — generated by\n"
        "# `python -m graph_loader.predictive_mock_data_generator`. Do not\n"
        "# hand-edit; regenerate instead. Deliberately isolated from\n"
        "# mock_data_generator.py / instance_nodes.yaml — see module docstring.\n"
        + yaml.dump(nodes, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    (mock_data_dir / "forecast_projection_edges.yaml").write_text(
        "---\n# Forward-dated forecast projection mock relationships — generated by\n"
        "# `python -m graph_loader.predictive_mock_data_generator`. Do not\n"
        "# hand-edit; regenerate instead.\n"
        + yaml.dump(edges, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )
    print(f"Generated {len(nodes)} forecast-projection nodes and {len(edges)} edges in {mock_data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
