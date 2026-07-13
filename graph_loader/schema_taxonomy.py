"""Single source of truth for the Neo4j-native ontology schema.

This module is the canonical definition referenced by both the loader
(`neo4j_loader.py`, `cypher_generator.py`) and the validators
(`validate_graph.py`, `validate_neo4j_graph.py`), so the documentation in
`docs/neo4j_data_model.md` and the code can never silently drift apart.

Base label: every node written to Neo4j carries a generic ``GraphNode``
label (successor to the old ``OntologyNode`` label) in addition to its
specific type label(s), so cross-cutting queries (id uniqueness, full-text
search, "all nodes") do not need to enumerate every concrete label.
"""

from __future__ import annotations

GRAPH_NODE_LABEL = "GraphNode"

# Map each YAML `label` value to the full set of Neo4j labels a node with
# that YAML label should carry (its own type label, an optional semantic
# alias, and the generic base label). The YAML `label` value itself is
# always applied as the primary label in addition to this list.
LABEL_HIERARCHY: dict[str, list[str]] = {
    "KPI": ["KPI", GRAPH_NODE_LABEL],
    "SKU": ["SKU", GRAPH_NODE_LABEL],
    "DistributionCenter": ["DistributionCenter", GRAPH_NODE_LABEL],
    "Supplier": ["Supplier", GRAPH_NODE_LABEL],
    "CausalDriver": ["CausalDriver", GRAPH_NODE_LABEL],
    "IntermediateFactor": ["CausalMediator", GRAPH_NODE_LABEL],
    "CausalMediator": ["CausalMediator", GRAPH_NODE_LABEL],
    "Intervention": ["Intervention", GRAPH_NODE_LABEL],
    "GoldTable": ["GoldTable", GRAPH_NODE_LABEL],
    "GeopoliticalRisk": ["GeopoliticalRisk", "RiskNode", GRAPH_NODE_LABEL],
    "SupplyRisk": ["SupplyRisk", "RiskNode", GRAPH_NODE_LABEL],
    "DemandRisk": ["DemandRisk", "RiskNode", GRAPH_NODE_LABEL],
    "LogisticsRisk": ["LogisticsRisk", "RiskNode", GRAPH_NODE_LABEL],
    "ComplianceRequirement": ["ComplianceRequirement", "RiskNode", GRAPH_NODE_LABEL],
    "Carrier": ["Carrier", GRAPH_NODE_LABEL],
    "Port": ["Port", GRAPH_NODE_LABEL],
    "TransportLane": ["TransportLane", GRAPH_NODE_LABEL],
    # ── Mock business instance / evidence labels (Milestone 2) ──────────────
    "Customer": ["Customer", GRAPH_NODE_LABEL],
    "PurchaseOrder": ["PurchaseOrder", "InstanceRecord", GRAPH_NODE_LABEL],
    "InventorySnapshot": ["InventorySnapshot", "InstanceRecord", GRAPH_NODE_LABEL],
    "DemandForecastSnapshot": ["DemandForecastSnapshot", "InstanceRecord", GRAPH_NODE_LABEL],
    "Shipment": ["Shipment", "InstanceRecord", GRAPH_NODE_LABEL],
    "KPIObservation": ["KPIObservation", "InstanceRecord", GRAPH_NODE_LABEL],
}

# The set of valid values for a node's YAML `label` property.
APPROVED_NODE_LABELS: set[str] = set(LABEL_HIERARCHY)

# Labels whose nodes are dated business-instance/evidence records (as
# opposed to concept or master-data nodes), used to decide which labels
# get a `.date` index and which show up in instance-specific validation.
INSTANCE_LABELS: list[str] = [
    "PurchaseOrder",
    "InventorySnapshot",
    "DemandForecastSnapshot",
    "Shipment",
    "KPIObservation",
]

# The set of valid values for an edge's YAML `type` property.
# Causal/ontology relationships: CAUSES, CONTRIBUTES_TO, MEDIATES and
# AMPLIFIES are the causal-chain edge types (only CAUSES/CONTRIBUTES_TO are
# used in the current ontology data; MEDIATES/AMPLIFIES are approved for
# future use per docs/neo4j_data_model.md). MITIGATES links interventions to
# drivers. The next four are business/structural relationships from the
# core ontology. The final six are the Milestone 2 mock-instance
# structural/evidence relationships.
APPROVED_RELATIONSHIP_TYPES: set[str] = {
    "CAUSES",
    "CONTRIBUTES_TO",
    "MEDIATES",
    "AMPLIFIES",
    "MITIGATES",
    "SUPPLIED_BY",
    "STORED_AT",
    "SHIPS_TO",
    "SUPPLIES_TO",
    "EVIDENCES",
    "OBSERVES_KPI",
    "FOR_SKU",
    "AT_DC",
    "FROM_SUPPLIER",
    "TO_CUSTOMER",
}

# Minimum required properties per YAML node label, derived from what is
# already present on every existing node carrying that label (so validation
# passes against the current ontology data without requiring edits to it).
REQUIRED_PROPERTIES_BY_LABEL: dict[str, list[str]] = {
    "KPI": ["id", "label", "name", "description", "directionality"],
    "SKU": ["id", "label", "name", "description", "category"],
    "DistributionCenter": ["id", "label", "name", "description", "region", "country"],
    "Supplier": ["id", "label", "name", "description", "tier", "country_of_origin"],
    "CausalDriver": ["id", "label", "name", "description", "domain", "rca_relevance"],
    "IntermediateFactor": ["id", "label", "name", "description"],
    "Intervention": [
        "id", "label", "name", "description",
        "action_owner", "approval_required", "lead_time_days",
    ],
    "GoldTable": ["id", "label", "name", "description", "catalog", "schema", "grain"],
    "GeopoliticalRisk": ["id", "label", "name", "description", "risk_category"],
    "SupplyRisk": ["id", "label", "name", "description", "risk_category"],
    "DemandRisk": ["id", "label", "name", "description", "risk_category"],
    "LogisticsRisk": ["id", "label", "name", "description", "risk_category"],
    "ComplianceRequirement": ["id", "label", "name", "description", "risk_category"],
    "Carrier": ["id", "label", "name", "mode", "reliability_score"],
    "Port": ["id", "label", "name", "country", "risk_level", "avg_dwell_days"],
    "TransportLane": [
        "id", "label", "name",
        "origin_port", "destination_dc", "avg_transit_days", "mode", "is_primary",
    ],
    "Customer": ["id", "label", "name", "description", "region", "channel", "tier"],
    "PurchaseOrder": [
        "id", "label", "name", "description", "sku_id", "supplier_id", "dc_id",
        "order_date", "promised_arrival_date", "actual_arrival_date",
        "quantity_ordered", "quantity_received",
        "lead_time_days_planned", "lead_time_days_actual", "delay_days", "status",
    ],
    "InventorySnapshot": [
        "id", "label", "name", "description", "sku_id", "dc_id", "date",
        "on_hand_units", "safety_stock_units", "avg_daily_demand_units",
        "inventory_cover_days", "is_below_safety_stock", "grain",
    ],
    "DemandForecastSnapshot": [
        "id", "label", "name", "description", "sku_id", "dc_id", "date",
        "forecast_units", "actual_demand_units", "forecast_error_pct",
        "bias_direction", "promotion_flag", "grain",
    ],
    "Shipment": [
        "id", "label", "name", "description", "sku_id", "dc_id", "customer_id",
        "order_date", "promised_delivery_date", "actual_delivery_date",
        "quantity_ordered", "quantity_shipped", "otif_flag", "perfect_order_flag", "grain",
    ],
    "KPIObservation": [
        "id", "label", "name", "description", "kpi_id", "sku_id", "dc_id",
        "date", "value", "threshold_breached", "grain",
    ],
}

# Core KPIs used as the standard "does the causal graph actually reach a
# KPI" smoke test in live validation.
CORE_KPI_IDS: list[str] = ["stockout_rate", "fill_rate", "otifd", "days_of_supply"]

# Neo4j labels that get a dedicated `.id` range index (in addition to the
# generic GraphNode-wide constraint/indexes) for fast label-scoped lookups.
INDEXED_LABELS: list[str] = [
    "KPI",
    "SKU",
    "DistributionCenter",
    "Supplier",
    "CausalDriver",
    "CausalMediator",
    "Intervention",
    "GoldTable",
    "RiskNode",
    "Carrier",
    "Port",
    "TransportLane",
    "Customer",
    "PurchaseOrder",
    "InventorySnapshot",
    "DemandForecastSnapshot",
    "Shipment",
    "KPIObservation",
]

# Labels that additionally get a `.date` range index, since instance
# records are queried by date range far more often than by id alone.
DATE_INDEXED_LABELS: list[str] = list(INSTANCE_LABELS)


def relationship_id(source: str, rel_type: str, target: str) -> str:
    """Deterministic, stable relationship id used as the MERGE key.

    Using ``source::TYPE::target`` (rather than relying on Neo4j's internal
    relationship id) makes re-running the loader idempotent and lets YAML
    validation detect duplicate edge definitions before they ever reach
    Neo4j.
    """
    return f"{source}::{rel_type}::{target}"
