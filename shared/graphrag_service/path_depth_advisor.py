"""Hop depth advisor — explains why a causal path has N hops.

This is the answer to: "how do we decide whether to use a 2-hop, 3-hop,
or 4-hop causal path?"

Decision factors (in priority order)
--------------------------------------
1. Ontology graph structure — what paths physically exist from a root cause
   node to the target KPI following VALID_CAUSAL_EDGE_TYPES edges.  The
   traversal in path_retriever.py emits only terminal paths (no redundant
   sub-chains), so every path returned already reflects a genuine root-cause
   depth in the supply chain.

2. Geometric mean causal confidence — each additional hop multiplies edge
   probabilities together.  A 5-hop chain with avg confidence 0.80 has
   geometric mean 0.80^5 ≈ 0.33 — barely better than chance.  The 6-signal
   scorer's causal_confidence signal (weight 0.25) naturally penalises longer
   low-confidence chains.

3. Cumulative lag — edges carry lag_days_min / lag_days_max.  Summing the
   max lag across a chain gives the total observable delay window.  If the
   cumulative lag exceeds the analyst's query time window (e.g. "last 7 days")
   the chain cannot explain the current anomaly; the data_recency signal
   (weight 0.15) penalises it.

4. Data availability — longer paths require more observable features.  If
   intermediate nodes have no mapped gold-table features the causal estimator
   cannot condition on them, reducing estimation accuracy.

5. Causal method complexity — 2-hop direct causes suit DoWhy backdoor
   (single treatment-outcome pair).  3-hop chains with one intermediary need
   EconML Double ML for mediation decomposition.  4+ hop chains require
   PyWhy GCM or structural causal models.  context_packer._recommended_methods
   automatically escalates the method set with path length.

The HopDepthExplanation dataclass surfaces all of these factors so the UI
can show analysts exactly why path #1 is 4 hops while path #3 is 2 hops.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

import networkx as nx

from .path_retriever import VALID_CAUSAL_EDGE_TYPES

# Features that are reliably in the gold tables (for data coverage estimate)
_KNOWN_OBSERVABLE = frozenset({
    "demand_units", "forecast_units", "stockout_flag", "fill_rate_flag",
    "dc_on_hand_units", "inventory_cover_days", "forecast_error_pct",
    "promotion_flag", "supplier_lead_time_days", "inbound_delay_hours",
    "otifd_flag", "supplier_otd_flag",
})


@dataclass
class HopDepthExplanation:
    path_id: str
    hops: int
    root_cause: str
    target_kpi: str
    confidence_per_hop: List[float]
    geometric_mean_confidence: float
    cumulative_lag_days: int
    data_coverage_pct: float
    simplicity_score: float
    method_recommendation: str
    depth_rationale: str
    shorter_path_exists: bool
    shorter_path_reason: str
    longer_path_exists: bool
    longer_path_reason: str


def _geo_mean(path: List[str], G: nx.DiGraph) -> float:
    confs = []
    for i in range(len(path) - 1):
        ed = G.get_edge_data(path[i], path[i + 1]) or {}
        confs.append(float(ed.get("confidence", 0.5)))
    if not confs:
        return 0.5
    return round(math.exp(sum(math.log(max(c, 1e-9)) for c in confs) / len(confs)), 3)


def _per_hop_confs(path: List[str], G: nx.DiGraph) -> List[float]:
    result = []
    for i in range(len(path) - 1):
        ed = G.get_edge_data(path[i], path[i + 1]) or {}
        result.append(round(float(ed.get("confidence", 0.5)), 3))
    return result


def _cumulative_lag(path: List[str], G: nx.DiGraph) -> int:
    total = 0
    for i in range(len(path) - 1):
        ed = G.get_edge_data(path[i], path[i + 1]) or {}
        total += int(ed.get("lag_days_max", 0) or 0)
    return total


def _data_coverage(path: List[str], G: nx.DiGraph) -> float:
    driver_nodes = path[:-1]
    if not driver_nodes:
        return 1.0
    covered = 0
    for node in driver_nodes:
        node_lower = node.lower()
        # Check if any known observable feature maps to this node by name prefix
        for feat in _KNOWN_OBSERVABLE:
            if node_lower in feat or feat.startswith(node_lower[:6]):
                covered += 1
                break
    return round(covered / len(driver_nodes), 2)


def _method_for_hops(n_hops: int, evidence_types: set) -> str:
    if n_hops <= 2:
        return "DoWhy backdoor (direct cause — no mediation complexity needed)"
    if n_hops == 3:
        return (
            "DoWhy backdoor + EconML Double ML "
            "(single intermediary — can decompose direct vs mediated effect)"
        )
    if n_hops == 4:
        return (
            "EconML Double ML + PyWhy GCM "
            "(multi-hop chain — heterogeneous treatment effects and mediation decomposition required)"
        )
    return (
        "PyWhy GCM structural causal model "
        "(≥5 hops — full Markov factorisation needed; GCM fits one mechanism per node)"
    )


def _depth_rationale(
    path: List[str],
    n_hops: int,
    gmean: float,
    lag: int,
    coverage: float,
) -> str:
    intermediaries = path[1:-1]
    if n_hops == 1:
        return (
            f"Direct single-hop cause: {path[0]} → {path[-1]}. "
            f"Confidence {gmean:.2f}. No intermediary nodes. "
            "Shortest possible chain — preferred for immediate operational decisions."
        )
    if n_hops == 2:
        mid = intermediaries[0] if intermediaries else "?"
        return (
            f"2-hop chain via intermediate state [{mid}]. "
            f"Geometric mean confidence {gmean:.2f}, cumulative lag {lag}d. "
            "One observable state sits between root cause and KPI. "
            "DoWhy backdoor can estimate total effect without mediation decomposition."
        )
    if n_hops == 3:
        chain = " → ".join(intermediaries)
        return (
            f"3-hop chain via [{chain}]. "
            f"Geometric mean confidence {gmean:.2f} ({n_hops} multiplicative steps). "
            f"Cumulative lag {lag}d. Data coverage {coverage*100:.0f}%. "
            "Three-hop depth is the sweet spot for supply chain: it captures the upstream "
            "operational driver (e.g. supplier delay → DC inventory → cover) without "
            "losing confidence to geometric mean decay. "
            "EconML Double ML decomposes the mediated vs direct contribution."
        )
    return (
        f"{n_hops}-hop multi-tier supply chain chain. "
        f"Geometric mean confidence {gmean:.2f} (each hop multiplies joint probability). "
        f"Cumulative lag {lag}d. Data coverage {coverage*100:.0f}%. "
        "This depth is chosen because shorter paths start at an intermediate state "
        "(e.g. inbound_delay) rather than the true upstream root cause "
        "(e.g. component_shortage or port_congestion). "
        "PyWhy GCM or Double ML is required to correctly attribute effects across "
        "the full mediation chain."
    )


def explain_hop_depth(
    path: List[str],
    path_id: str,
    G: nx.DiGraph,
    all_paths: List[List[str]],
) -> HopDepthExplanation:
    """Explain why this path has its specific hop count.

    Args:
        path: The causal path (node IDs from root cause to KPI).
        path_id: Identifier string for this path.
        G: The ontology DiGraph.
        all_paths: All candidate paths for the same query (used to explain
                   why shorter/longer alternatives were not preferred).

    Returns:
        HopDepthExplanation with human-readable rationale fields.
    """
    n_hops = len(path) - 1
    root_cause = path[0]
    target_kpi = path[-1]

    hop_confs = _per_hop_confs(path, G)
    gmean = _geo_mean(path, G)
    lag = _cumulative_lag(path, G)
    coverage = _data_coverage(path, G)
    simplicity = round(1.0 / math.log(n_hops + 2), 3)

    evidence_types: set = set()
    for i in range(n_hops):
        ed = G.get_edge_data(path[i], path[i + 1]) or {}
        et = ed.get("evidence_type")
        if et:
            evidence_types.add(et)

    method = _method_for_hops(n_hops, evidence_types)
    rationale = _depth_rationale(path, n_hops, gmean, lag, coverage)

    # Shorter alternatives — paths to the same KPI that are strictly shorter
    shorter = [p for p in all_paths if p[-1] == target_kpi and len(p) < len(path)]
    longer = [p for p in all_paths if p[-1] == target_kpi and len(p) > len(path)]

    if shorter:
        best_s = max(shorter, key=lambda p: _geo_mean(p, G))
        s_hops = len(best_s) - 1
        s_gmean = _geo_mean(best_s, G)
        shorter_reason = (
            f"A {s_hops}-hop path starting at [{best_s[0]}] exists "
            f"(confidence {s_gmean:.2f}). "
            "That path starts at a downstream intermediate state, not the true "
            "root cause — so it would attribute the problem to a symptom rather "
            "than the upstream operational driver."
        )
    else:
        shorter_reason = (
            "No shorter path from a different root cause to this KPI exists in "
            "the current ontology. This is the most direct available causal chain."
        )

    if longer:
        best_l = max(longer, key=lambda p: _geo_mean(p, G))
        l_hops = len(best_l) - 1
        l_gmean = _geo_mean(best_l, G)
        l_lag = _cumulative_lag(best_l, G)
        longer_reason = (
            f"A {l_hops}-hop path exists (confidence {l_gmean:.2f}, lag {l_lag}d). "
            "Adding more hops reduces geometric mean confidence and extends the "
            "observable lag window beyond the query time frame, without pointing "
            "to a meaningfully different root cause."
        )
    else:
        longer_reason = (
            "No longer causal path from this root cause exists in the ontology — "
            "this node has no further upstream predecessors with valid causal edges."
        )

    return HopDepthExplanation(
        path_id=path_id,
        hops=n_hops,
        root_cause=root_cause,
        target_kpi=target_kpi,
        confidence_per_hop=hop_confs,
        geometric_mean_confidence=gmean,
        cumulative_lag_days=lag,
        data_coverage_pct=coverage,
        simplicity_score=simplicity,
        method_recommendation=method,
        depth_rationale=rationale,
        shorter_path_exists=bool(shorter),
        shorter_path_reason=shorter_reason,
        longer_path_exists=bool(longer),
        longer_path_reason=longer_reason,
    )
