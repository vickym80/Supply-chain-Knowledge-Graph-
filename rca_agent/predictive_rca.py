"""Predictive ("future-dates") causal analysis — a projection layer, not a
new causal estimator.

Reuses the existing candidate-path retrieval machinery and each edge's
already-estimated `ate_estimate` (read live off the cached graph, the same
pattern `graphrag_service/main.py::_path_to_dict` already uses) to project
how a forecasted future change in an upstream driver would propagate to the
target KPI. This is explicitly NOT a new DoWhy/EconML fit — there is no
future data to regress on — and it never writes back to Neo4j, consistent
with `docs/causal_reestimation_design.md`'s rejection of per-request causal
re-estimation and online/incremental inference.

Isolated from `graphrag_service.main.post_rca_query` on purpose: this module
and its route are pure additions, sharing only read-only, already-existing
building blocks (`aresolve_context`, `retrieve_paths`, the cached graph)
with zero modification to any of them.
"""

from __future__ import annotations

import re
import time
from typing import Any, Optional

import networkx as nx

from graphrag_service.entity_resolver import aresolve_context
from graphrag_service.hybrid_retriever import retrieve_paths

# Deliberately a NEW, standalone parser — not a modification of
# graphrag_service.entity_resolver._resolve_time_window_regex, which has
# test-hardcoded assertions on its existing (past-only) behavior.
_NEXT_N_DAYS = re.compile(r"next\s+(\d+)\s+days?", re.IGNORECASE)
_IN_N_DAYS = re.compile(r"\bin\s+(\d+)\s+days?", re.IGNORECASE)
_NEXT_WEEK = re.compile(r"(?:next|upcoming)\s+week", re.IGNORECASE)
_NEXT_MONTH = re.compile(r"(?:next|upcoming)\s+month", re.IGNORECASE)

DEFAULT_HORIZON_DAYS = 14  # matches a horizon predictive_mock_data_generator.py always generates


def _resolve_future_horizon(query: str) -> int:
    """Extract a forward-looking horizon (in days) from the question."""
    for pattern in (_NEXT_N_DAYS, _IN_N_DAYS):
        m = pattern.search(query)
        if m:
            return int(m.group(1))
    if _NEXT_WEEK.search(query):
        return 7
    if _NEXT_MONTH.search(query):
        return 30
    return DEFAULT_HORIZON_DAYS


def _fetch_forecast_projections(
    neo4j_client: Any, sku_id: str, dc_id: str, horizon_days: int
) -> list[dict[str, Any]]:
    """Read-only lookup of ForecastProjection nodes for this SKU/DC/horizon."""
    if neo4j_client is None:
        return []
    cypher = """
    MATCH (f:ForecastProjection)
    WHERE f.sku_id = $sku_id AND f.dc_id = $dc_id AND f.horizon_days = $horizon_days
    RETURN f.driver_id AS driver_id, f.metric AS metric,
           f.as_of_date AS as_of_date, f.target_date AS target_date,
           f.baseline_value AS baseline_value, f.projected_value AS projected_value,
           f.projected_delta AS projected_delta, f.projected_delta_pct AS projected_delta_pct,
           f.confidence_low AS confidence_low, f.confidence_high AS confidence_high,
           f.forecast_method AS forecast_method
    """
    return neo4j_client.run_query(cypher, {"sku_id": sku_id, "dc_id": dc_id, "horizon_days": horizon_days})


def _project_path(path: list[str], graph: nx.DiGraph, projection: dict[str, Any]) -> dict[str, Any]:
    """Chain-multiply a projected driver delta through each hop's existing
    ate_estimate. Never fabricates a number: if any hop lacks an ATE, the
    projected_kpi_delta is None and insufficient_ate_coverage is flagged —
    same honesty-flag pattern as p_value_available/data_source_degraded
    elsewhere in rca_agent/schemas.py."""
    hop_chain: list[dict[str, Any]] = []
    combined_ate = 1.0
    ate_available = True
    earliest_valid_from: Optional[str] = None

    for i in range(len(path) - 1):
        edge_attrs = graph.edges.get((path[i], path[i + 1]), {})
        ate = edge_attrs.get("ate_estimate")
        hop_chain.append({
            "source": path[i],
            "target": path[i + 1],
            "ate_estimate": ate,
            "ate_available": ate is not None,
        })
        if ate is None:
            ate_available = False
        else:
            combined_ate *= ate
        valid_from = edge_attrs.get("valid_from")
        if valid_from and (earliest_valid_from is None or valid_from < earliest_valid_from):
            earliest_valid_from = valid_from

    projected_driver_delta = projection["projected_delta"]
    projected_kpi_delta = round(projected_driver_delta * combined_ate, 6) if ate_available else None

    return {
        "driver_id": projection["driver_id"],
        "metric": projection["metric"],
        "causal_path": " → ".join(path),
        "as_of_date": projection["as_of_date"],
        "target_date": projection["target_date"],
        "forecast_method": projection["forecast_method"],
        "baseline_value": projection["baseline_value"],
        "projected_value": projection["projected_value"],
        "projected_driver_delta": projected_driver_delta,
        "projected_driver_delta_pct": projection["projected_delta_pct"],
        "hop_ate_chain": hop_chain,
        "projected_kpi_delta": projected_kpi_delta,
        "is_projection": True,
        "insufficient_ate_coverage": not ate_available,
        "based_on_ate_valid_from": earliest_valid_from,
    }


async def run_predictive_rca(
    query: str,
    graph: nx.DiGraph,
    neo4j_client: Any,
) -> dict[str, Any]:
    """Top-level entry point for the new /rca/predict route.

    Read-only throughout: never writes anything back to Neo4j, and computes
    no new causal estimate — it propagates an existing edge ate_estimate
    through a forecasted driver movement. See module docstring.
    """
    t0 = time.perf_counter()
    resolved = await aresolve_context(query)
    kpi = resolved.target_kpi or "stockout_rate"
    sku_id = resolved.resolved_entities.sku_id if resolved.resolved_entities else None
    dc_id = resolved.resolved_entities.dc_id if resolved.resolved_entities else None
    horizon_days = _resolve_future_horizon(query)

    lifecycle: list[dict[str, Any]] = [{
        "stage": "entity_resolution",
        "method": "embedding+llm",
        "duration_ms": round((time.perf_counter() - t0) * 1000),
        "entities": {"kpi": kpi, "sku_id": sku_id, "dc_id": dc_id, "horizon_days": horizon_days},
    }]

    # time_window here only feeds retrieve_paths' internal data-recency scoring
    # heuristic (ranking which candidate paths to consider) — it does not affect
    # the projection math below, which uses the ForecastProjection's own
    # as_of_date/target_date instead.
    business_context = {"sku_id": sku_id or "", "dc_id": dc_id or ""}
    time_window = f"last_{horizon_days}_days"

    # max_paths is wider than post_rca_query's default (5): the projection
    # step below only produces output for paths whose head driver happens to
    # have a ForecastProjection record, so casting a wider net over candidate
    # paths increases the chance of a match without changing which paths are
    # considered "best" for the existing backward-looking flow (unaffected —
    # this call is local to this new module).
    t1 = time.perf_counter()
    scored_candidates = retrieve_paths(
        graph, kpi,
        business_context=business_context,
        time_window=time_window,
        max_paths=15,
        max_depth=5,
        neo4j_client=neo4j_client,
    )
    lifecycle.append({
        "stage": "path_retrieval",
        "method": "hybrid_retrieval(networkx+neo4j)",
        "duration_ms": round((time.perf_counter() - t1) * 1000),
        "paths_found": len(scored_candidates),
    })

    t2 = time.perf_counter()
    predicted_risk_drivers: list[dict[str, Any]] = []
    seen_drivers: set[str] = set()
    if sku_id and dc_id:
        projections_by_driver = {
            p["driver_id"]: p for p in _fetch_forecast_projections(neo4j_client, sku_id, dc_id, horizon_days)
        }
        for path, _score in scored_candidates:
            projection = projections_by_driver.get(path[0])
            # retrieve_paths can return multiple candidate paths sharing the
            # same head driver (e.g. a 3-hop and a 5-hop path both starting
            # at demand_spike) — keep only the first (best-scored, since
            # scored_candidates is already sorted) match per driver so a
            # driver never appears twice in the response.
            if projection is not None and path[0] not in seen_drivers:
                seen_drivers.add(path[0])
                predicted_risk_drivers.append(_project_path(path, graph, projection))

    predicted_risk_drivers.sort(
        key=lambda d: (
            d["projected_kpi_delta"] is None,
            -abs(d["projected_kpi_delta"]) if d["projected_kpi_delta"] is not None else 0,
        )
    )
    lifecycle.append({
        "stage": "projection",
        "method": "ate_chain_propagation (reads existing edge ate_estimate — no new causal estimator)",
        "duration_ms": round((time.perf_counter() - t2) * 1000),
        "predicted_risk_drivers_identified": len(predicted_risk_drivers),
    })

    return {
        "query": query,
        "target_kpi": kpi,
        "resolved_context": {
            "sku_id": sku_id,
            "dc_id": dc_id,
            "horizon_days": horizon_days,
            "as_of_date": predicted_risk_drivers[0]["as_of_date"] if predicted_risk_drivers else None,
            "target_date": predicted_risk_drivers[0]["target_date"] if predicted_risk_drivers else None,
        },
        "predicted_risk_drivers": predicted_risk_drivers,
        "is_projection": True,
        "disclaimer": (
            "Projection based on forecasted driver movement and existing causal "
            "ATE priors from the knowledge graph; not a new statistical fit."
        ),
        "lifecycle": lifecycle,
    }
