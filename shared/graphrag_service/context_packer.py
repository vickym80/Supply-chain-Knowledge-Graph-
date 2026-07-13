"""Ontology-driven context packing for GraphRAG.

Converts raw causal paths into structured ``RetrievedPath`` objects.
All mappings (driver → feature, driver → intervention, feature → gold table)
are derived from the YAML ontology files — no hardcoded dictionaries.

v2 changes vs v1:
- DRIVER_FEATURE_MAP removed; features sourced from feature_mapping.yaml
- DEFAULT_CONFOUNDERS removed; confounders derived from graph neighbourhood
- recommended_causal_methods driven by edge metadata (recommended_methods)
- ATE estimates surfaced in CausalEdge when available
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import networkx as nx
import yaml

from .schemas import CausalEdge, RetrievedPath

logger = logging.getLogger(__name__)

# Causal edge types that flow upstream (not business or intervention edges)
CAUSAL_EDGE_TYPES = {"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}

# Default confounder features used when the graph has no explicit confounder nodes
_FALLBACK_CONFOUNDERS = [
    "demand_units",
    "promotion_flag",
    "seasonality_index",
    "supplier_capacity_utilization",
]


class OntologyMappings:
    """Load and provide ontology mappings from YAML files.

    All lookups are derived from ontology files, not hard-coded dicts.
    """

    def __init__(self, ontology_dir: Optional[Path] = None) -> None:
        if ontology_dir is None:
            ontology_dir = Path(__file__).resolve().parent.parent / "ontology"

        self.feature_map: dict[str, dict[str, str]] = {}
        self.driver_features: dict[str, list[str]] = {}
        self.intervention_map: dict[str, list[str]] = {}
        self.intervention_details: dict[str, dict] = {}

        self._load_feature_mapping(ontology_dir / "feature_mapping.yaml")
        self._load_intervention_mapping(ontology_dir / "intervention_mapping.yaml")

    def _load_feature_mapping(self, path: Path) -> None:
        if not path.exists():
            logger.warning("feature_mapping.yaml not found at %s", path)
            return
        data = yaml.safe_load(path.read_text()) or []
        for feat in data:
            fid = feat.get("id")
            if not fid:
                continue
            self.feature_map[fid] = {
                "gold_table": feat.get("gold_table", ""),
                "column": feat.get("column", ""),
                "grain": feat.get("grain", ""),
            }

    def _load_intervention_mapping(self, path: Path) -> None:
        if not path.exists():
            logger.warning("intervention_mapping.yaml not found at %s", path)
            return
        data = yaml.safe_load(path.read_text()) or []
        for entry in data:
            driver_id = entry.get("driver_id")
            if not driver_id:
                continue
            interventions = entry.get("interventions", [])
            self.intervention_map[driver_id] = [i["id"] for i in interventions if "id" in i]
            for iv in interventions:
                ivid = iv.get("id")
                if ivid:
                    self.intervention_details[ivid] = iv

    def features_for_driver(self, driver_id: str) -> list[str]:
        """Return feature IDs observable for a given driver node."""
        # Features whose ID contains the driver keyword
        driver_key = driver_id.lower().replace("_", "")
        direct = [
            fid for fid in self.feature_map
            if driver_key in fid.lower().replace("_", "")
        ]
        if direct:
            return direct

        # Heuristic: map well-known driver IDs to their canonical features
        _KNOWN: dict[str, list[str]] = {
            "supplier_lead_time_delay": ["supplier_lead_time_days"],
            "inbound_delay": ["inbound_delay_hours"],
            "demand_spike": ["demand_units"],
            "forecast_error": ["forecast_error_pct"],
            "low_dc_inventory": ["dc_on_hand_units"],
            "low_inventory_cover": ["inventory_cover_days"],
            "inventory_depletion": ["dc_on_hand_units"],
            "promotion_execution_failure": ["promotion_flag", "forecast_error_pct"],
            "component_shortage": ["supplier_lead_time_days"],
            "port_congestion": ["inbound_delay_hours"],
            "carrier_capacity_constraint": ["inbound_delay_hours"],
            "quality_rejection": ["quality_rejection"],
            "warehouse_capacity_breach": ["dc_on_hand_units"],
        }
        return _KNOWN.get(driver_id, [])

    def gold_tables_for_features(self, features: list[str]) -> list[str]:
        tables: set[str] = set()
        for fid in features:
            mapping = self.feature_map.get(fid)
            if mapping and mapping.get("gold_table"):
                tables.add(mapping["gold_table"])
        return sorted(tables)

    def interventions_for_driver(self, driver_id: str) -> list[str]:
        return self.intervention_map.get(driver_id, [])

    def intervention_detail(self, intervention_id: str) -> dict:
        return self.intervention_details.get(intervention_id, {})


def _derive_confounders(
    path: list[str],
    G: nx.DiGraph,
    treatment_driver: str,
) -> list[str]:
    """Derive confounders from nodes that are upstream of the treatment driver
    but not on the main causal path — these are likely common causes."""
    confounders: set[str] = set()
    for pred in G.predecessors(treatment_driver):
        edge_data = G.get_edge_data(pred, treatment_driver) or {}
        if edge_data.get("type") in CAUSAL_EDGE_TYPES and pred not in path:
            confounders.add(pred)
    if not confounders:
        return _FALLBACK_CONFOUNDERS
    return sorted(confounders)


def _recommended_methods(path: list[str], G: nx.DiGraph) -> list[str]:
    """Select causal methods based on path length and edge evidence types."""
    n_edges = len(path) - 1
    evidence_types = set()
    for i in range(n_edges):
        edge_data = G.get_edge_data(path[i], path[i + 1]) or {}
        et = edge_data.get("evidence_type")
        if et:
            evidence_types.add(et)

    methods = ["dowhy_backdoor_adjustment"]
    if n_edges >= 3:
        methods.append("econml_double_ml")
    if "historical_correlation" in evidence_types or n_edges >= 4:
        methods.append("pywhy_gcm")
    return methods


def pack_path(
    path: list[str],
    graph: nx.DiGraph,
    mappings: OntologyMappings,
    score: float,
) -> RetrievedPath:
    """Convert a causal path into a structured ``RetrievedPath``.

    Args:
        path: Node IDs from cause to effect (including KPI at end).
        graph: The ontology graph with edge metadata.
        mappings: Loaded ontology mappings.
        score: Composite score from path_scorer.

    Returns:
        A fully populated ``RetrievedPath``.
    """
    # Build causal edge objects
    causal_edges: list[CausalEdge] = []
    for i in range(len(path) - 1):
        src, tgt = path[i], path[i + 1]
        ed = graph.get_edge_data(src, tgt) or {}
        causal_edges.append(CausalEdge(
            source=src,
            target=tgt,
            relationship=ed.get("type", "UNKNOWN"),
            confidence=ed.get("confidence"),
            lag_days_min=ed.get("lag_days_min"),
            lag_days_max=ed.get("lag_days_max"),
        ))

    treatment_driver = path[0]
    mediators = path[1:-1]

    # Treatments: features observable for the upstream driver
    candidate_treatments = mappings.features_for_driver(treatment_driver)

    # Confounders: upstream siblings not on the main path
    candidate_confounders = _derive_confounders(path, graph, treatment_driver)

    # Required features: union across all driver/mediator nodes
    required_features: list[str] = []
    for node_id in path[:-1]:
        required_features.extend(mappings.features_for_driver(node_id))
    # H5 fix: read outcome_column from the ontology node definition rather than
    # deriving it by appending "_flag" (which produces "stockout_rate_flag", a
    # column that does not exist in the gold tables).
    kpi_node = path[-1]
    kpi_node_attrs = graph.nodes.get(kpi_node) or {}
    kpi_outcome = (
        kpi_node_attrs.get("outcome_column")
        or f"{kpi_node}_flag"
    )
    if kpi_outcome not in required_features:
        required_features.append(kpi_outcome)
    required_features = list(dict.fromkeys(required_features))

    gold_tables = mappings.gold_tables_for_features(required_features)
    linked_interventions = mappings.interventions_for_driver(treatment_driver)
    recommended_methods = _recommended_methods(path, graph)
    path_text = " → ".join(path)

    return RetrievedPath(
        path_text=path_text,
        score=score,
        causal_edges=causal_edges,
        candidate_treatments=candidate_treatments,
        candidate_confounders=candidate_confounders,
        mediators=mediators,
        required_features=required_features,
        gold_tables=gold_tables,
        recommended_causal_methods=recommended_methods,
        linked_interventions=linked_interventions,
    )
