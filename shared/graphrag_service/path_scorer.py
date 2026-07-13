"""6-signal composite path scorer.

Replaces the trivial ``1/len + avg_conf`` formula with a weighted composite
of six domain-informed signals.  Weights are configurable via
``PathScoringWeights``; defaults reflect supply chain RCA priorities.

Signals
-------
1. entity_match     (0.30) — Do path nodes reference the query's SKU/DC?
2. causal_confidence (0.25) — Geometric mean of edge confidences.
3. data_recency     (0.15) — Are required features fresh vs the time window?
4. kpi_relevance    (0.15) — Does the path carry applicable_kpis metadata?
5. data_availability (0.10) — Are all required_features mapped to gold tables?
6. path_simplicity  (0.05) — Shorter paths preferred (log penalty).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import networkx as nx


@dataclass
class PathScoringWeights:
    entity_match: float = 0.30
    causal_confidence: float = 0.25
    data_recency: float = 0.15
    kpi_relevance: float = 0.15
    data_availability: float = 0.10
    path_simplicity: float = 0.05


DEFAULT_WEIGHTS = PathScoringWeights()


@dataclass
class SignalBreakdown:
    entity_match: float = 0.0
    causal_confidence: float = 0.0
    data_recency: float = 0.0
    kpi_relevance: float = 0.0
    data_availability: float = 0.0
    path_simplicity: float = 0.0
    composite: float = 0.0


# Features that are almost always available in the gold tables
_BASELINE_AVAILABLE_FEATURES = frozenset({
    "demand_units", "forecast_units", "stockout_flag", "dc_on_hand_units",
    "inventory_cover_days", "forecast_error_pct", "promotion_flag",
    "supplier_lead_time_days", "inbound_delay_hours",
})

def _geometric_mean(values: list[float]) -> float:
    if not values:
        return 0.5
    log_sum = sum(math.log(max(v, 1e-9)) for v in values)
    return math.exp(log_sum / len(values))


def _entity_match_score(
    path: list[str],
    business_context: dict[str, str],
) -> float:
    """Score how well the path nodes match the query business context."""
    sku_id = (business_context.get("sku_id") or "").upper()
    dc_id = (business_context.get("dc_id") or "").upper()

    if not sku_id and not dc_id:
        return 0.5  # no context to match against

    path_nodes_upper = {n.upper() for n in path}
    matches = 0
    total = 0

    if sku_id:
        total += 1
        if sku_id in path_nodes_upper:
            matches += 1

    if dc_id:
        total += 1
        if dc_id in path_nodes_upper:
            matches += 1

    if total == 0:
        return 0.5

    direct_match = matches / total

    # Partial credit: if a node in the path shares a prefix with sku/dc
    if direct_match == 0:
        for node in path:
            node_upper = node.upper()
            if sku_id and node_upper.startswith(sku_id[:4]):
                direct_match = 0.4
                break
            if dc_id and node_upper.startswith(dc_id[:3]):
                direct_match = 0.4
                break

    return direct_match


def _causal_confidence_score(path: list[str], G: nx.DiGraph) -> float:
    """Geometric mean of edge confidence values along the path."""
    confidences = []
    for i in range(len(path) - 1):
        edge_data = G.get_edge_data(path[i], path[i + 1]) or {}
        try:
            conf = float(edge_data.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        confidences.append(max(0.0, min(conf, 1.0)))
    return _geometric_mean(confidences)


def _data_recency_score(
    path: list[str],
    G: nx.DiGraph,
    time_window: Optional[str],
) -> float:
    """Score based on how recently validated the path evidence is."""
    if not time_window:
        return 0.7  # neutral when no time window specified

    # Edges with is_validated=True and short lag get higher score
    total, validated = 0, 0
    max_lag = 0
    for i in range(len(path) - 1):
        edge_data = G.get_edge_data(path[i], path[i + 1]) or {}
        total += 1
        if edge_data.get("is_validated"):
            validated += 1
        lag = edge_data.get("lag_days_max", 0) or 0
        max_lag = max(max_lag, int(lag))

    validation_ratio = validated / total if total else 0.5

    # Penalise paths with cumulative lag > requested window
    if time_window and "7" in time_window and max_lag > 7:
        lag_penalty = 0.7
    elif time_window and "30" in time_window and max_lag > 30:
        lag_penalty = 0.7
    else:
        lag_penalty = 1.0

    return validation_ratio * lag_penalty


def _kpi_relevance_score(
    path: list[str],
    G: nx.DiGraph,
    target_kpi: str,
) -> float:
    """Score based on whether path edges carry applicable_kpis metadata."""
    if not path or len(path) < 2:
        return 0.5
    relevant_edges = 0
    total_edges = 0
    for i in range(len(path) - 1):
        edge_data = G.get_edge_data(path[i], path[i + 1]) or {}
        total_edges += 1
        applicable = edge_data.get("applicable_kpis") or []
        if target_kpi in applicable:
            relevant_edges += 1
    if total_edges == 0:
        return 0.5
    # If no edges carry metadata (v1 ontology), give neutral score
    if relevant_edges == 0 and total_edges > 0:
        return 0.65  # slight credit — old ontology doesn't have this field
    return relevant_edges / total_edges


def _data_availability_score(
    path: list[str],
    G: nx.DiGraph,
    feature_map: Optional[dict[str, list[str]]] = None,
) -> float:
    """Score based on how many path nodes have observable features mapped."""
    if not feature_map:
        # Fallback: check against baseline known-available features
        driver_nodes = [
            n for n in path[:-1]  # exclude KPI
            if (G.nodes.get(n) or {}).get("label") in ("CausalDriver", "IntermediateFactor")
        ]
        if not driver_nodes:
            return 0.7
        available = sum(1 for n in driver_nodes if n in _BASELINE_AVAILABLE_FEATURES or any(
            feat in _BASELINE_AVAILABLE_FEATURES for feat in [n + "_days", n + "_units", n + "_flag"]
        ))
        return min(1.0, 0.5 + 0.5 * (available / len(driver_nodes)))

    total, available = 0, 0
    for node in path[:-1]:
        features = feature_map.get(node, [])
        if features:
            total += 1
            available += 1
    return (available / total) if total else 0.7


def _path_simplicity_score(path: list[str]) -> float:
    """Shorter paths score higher (log penalty)."""
    return 1.0 / math.log(len(path) + 1)


def score_path(
    G: nx.DiGraph,
    path: list[str],
    business_context: Optional[dict[str, str]] = None,
    target_kpi: Optional[str] = None,
    time_window: Optional[str] = None,
    weights: PathScoringWeights = DEFAULT_WEIGHTS,
    feature_map: Optional[dict[str, list[str]]] = None,
) -> float:
    """Compute the composite 6-signal score for a causal path.

    Backwards compatible: when called with only ``G`` and ``path`` (as in v1
    tests and existing code), falls back to sensible defaults.

    Returns:
        A float in approximately [0.0, 1.5]; higher is better.
    """
    if not path or len(path) < 2:
        return 0.0

    ctx = business_context or {}
    kpi = target_kpi or (path[-1] if path else "")

    s1 = _entity_match_score(path, ctx)
    s2 = _causal_confidence_score(path, G)
    s3 = _data_recency_score(path, G, time_window)
    s4 = _kpi_relevance_score(path, G, kpi)
    s5 = _data_availability_score(path, G, feature_map)
    s6 = _path_simplicity_score(path)

    composite = (
        weights.entity_match * s1
        + weights.causal_confidence * s2
        + weights.data_recency * s3
        + weights.kpi_relevance * s4
        + weights.data_availability * s5
        + weights.path_simplicity * s6
    )
    return round(composite, 4)


def score_path_with_breakdown(
    G: nx.DiGraph,
    path: list[str],
    business_context: Optional[dict[str, str]] = None,
    target_kpi: Optional[str] = None,
    time_window: Optional[str] = None,
    weights: PathScoringWeights = DEFAULT_WEIGHTS,
) -> SignalBreakdown:
    """Same as score_path but returns per-signal breakdown for transparency."""
    ctx = business_context or {}
    kpi = target_kpi or (path[-1] if path else "")

    s1 = _entity_match_score(path, ctx)
    s2 = _causal_confidence_score(path, G)
    s3 = _data_recency_score(path, G, time_window)
    s4 = _kpi_relevance_score(path, G, kpi)
    s5 = _data_availability_score(path, G)
    s6 = _path_simplicity_score(path)

    composite = (
        weights.entity_match * s1
        + weights.causal_confidence * s2
        + weights.data_recency * s3
        + weights.kpi_relevance * s4
        + weights.data_availability * s5
        + weights.path_simplicity * s6
    )
    return SignalBreakdown(
        entity_match=round(s1, 4),
        causal_confidence=round(s2, 4),
        data_recency=round(s3, 4),
        kpi_relevance=round(s4, 4),
        data_availability=round(s5, 4),
        path_simplicity=round(s6, 4),
        composite=round(composite, 4),
    )
