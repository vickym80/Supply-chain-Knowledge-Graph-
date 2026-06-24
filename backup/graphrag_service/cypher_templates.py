"""Parameterized Cypher query templates for Neo4j.

All templates use ``$param`` placeholders — never f-string interpolation —
to prevent Cypher injection.  Pass a ``parameters`` dict when executing.

Usage::

    from graphrag_service.cypher_templates import CAUSAL_PATH_QUERY
    records = neo4j_client.run_query(CAUSAL_PATH_QUERY, {"kpi_id": "stockout_rate", "max_depth": 4})
"""

from __future__ import annotations

# ── Path Traversal ────────────────────────────────────────────────────────────

# Retrieve causal paths from any CausalDriver to a target KPI.
# Parameters: kpi_id (str), max_depth (int), limit (int)
CAUSAL_PATH_QUERY = """
MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES*1..$max_depth]->
             (kpi:KPI {id: $kpi_id})
WHERE ALL(r IN relationships(path) WHERE r.is_validated IS NULL OR r.is_validated = true)
WITH path,
     reduce(score = 0.0, r IN relationships(path) | score + coalesce(r.confidence, 0.5)) AS raw_score,
     length(path) AS hops
RETURN [n IN nodes(path) | n.id] AS node_ids,
       [r IN relationships(path) | {
           type: type(r),
           confidence: r.confidence,
           lag_min: r.lag_days_min,
           lag_max: r.lag_days_max,
           evidence_type: r.evidence_type,
           ate_estimate: r.ate_estimate
       }] AS edges,
       raw_score / hops AS avg_confidence_score,
       hops
ORDER BY avg_confidence_score DESC
LIMIT $limit
"""

# Retrieve ALL causal paths that lead to a KPI (broader, includes intermediate factors).
# Parameters: kpi_id (str), max_depth (int), limit (int)
FULL_CAUSAL_PATH_QUERY = """
MATCH path = (cause)-[:CAUSES|CONTRIBUTES_TO|MEDIATES*1..$max_depth]->
             (kpi:KPI {id: $kpi_id})
WHERE cause:CausalDriver OR cause:CausalMediator
WITH path,
     length(path) AS hops,
     reduce(conf = 1.0, r IN relationships(path) | conf * coalesce(r.confidence, 0.5)) AS path_confidence
RETURN [n IN nodes(path) | n.id] AS node_ids,
       [n IN nodes(path) | n.label] AS node_labels,
       path_confidence,
       hops
ORDER BY path_confidence DESC, hops ASC
LIMIT $limit
"""

# ── Entity & Subgraph Queries ─────────────────────────────────────────────────

# Retrieve full subgraph (1-hop neighbourhood) of a business entity.
# Parameters: entity_id (str)
ENTITY_SUBGRAPH_QUERY = """
MATCH (entity {id: $entity_id})-[r]-(neighbour)
RETURN entity.id AS entity_id,
       entity.name AS entity_name,
       labels(entity) AS entity_labels,
       type(r) AS rel_type,
       neighbour.id AS neighbour_id,
       neighbour.name AS neighbour_name,
       labels(neighbour) AS neighbour_labels
"""

# Get all CausalDrivers that can reach a given KPI within max_depth hops.
# Parameters: kpi_id (str), max_depth (int)
KPI_DRIVERS_QUERY = """
MATCH (driver:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES*1..$max_depth]->
      (kpi:KPI {id: $kpi_id})
RETURN DISTINCT driver.id AS driver_id,
                driver.name AS driver_name,
                driver.domain AS domain,
                driver.rca_relevance AS rca_relevance
ORDER BY driver.rca_relevance DESC, driver.name
"""

# Full-text search across ontology nodes by name or description.
# Parameters: search_text (str), limit (int)
ENTITY_FTS_QUERY = """
CALL db.index.fulltext.queryNodes('entity_name_fts', $search_text)
YIELD node, score
RETURN node.id AS id,
       node.name AS name,
       node.label AS label,
       labels(node) AS all_labels,
       score
ORDER BY score DESC
LIMIT $limit
"""

# ── Feature & Data Mapping ────────────────────────────────────────────────────

# Retrieve features observable for a driver via OBSERVED_BY edges.
# Parameters: driver_id (str)
DRIVER_TO_FEATURE_QUERY = """
MATCH (driver:CausalDriver {id: $driver_id})
      -[:OBSERVED_BY]->(feature:Feature)
      -[:DERIVED_FROM]->(column:DataColumn)
      -[:BELONGS_TO]->(table:GoldTable)
RETURN driver.id AS driver_id,
       feature.id AS feature_id,
       feature.name AS feature_name,
       column.column AS column_name,
       table.id AS gold_table_id,
       feature.grain AS grain
"""

# ── Intervention Queries ──────────────────────────────────────────────────────

# Retrieve interventions that mitigate a given driver, with approval info.
# Parameters: driver_id (str)
DRIVER_TO_INTERVENTION_QUERY = """
MATCH (intervention:Intervention)-[:MITIGATES]->(driver:CausalDriver {id: $driver_id})
RETURN intervention.id AS intervention_id,
       intervention.name AS intervention_name,
       intervention.action_owner AS action_owner,
       intervention.approval_required AS approval_required,
       intervention.system_of_record AS system_of_record,
       intervention.lead_time_days AS lead_time_days
ORDER BY intervention.approval_required ASC, intervention.lead_time_days ASC
"""

# Retrieve feasibility details for a list of interventions.
# Parameters: intervention_ids (list[str])
INTERVENTION_FEASIBILITY_QUERY = """
UNWIND $intervention_ids AS iid
MATCH (intervention:Intervention {id: iid})
OPTIONAL MATCH (intervention)-[:MITIGATES]->(driver:CausalDriver)
RETURN intervention.id AS intervention_id,
       intervention.name AS name,
       intervention.action_owner AS action_owner,
       intervention.approval_required AS approval_required,
       intervention.lead_time_days AS lead_time_days,
       collect(driver.id) AS mitigated_drivers
"""

# ── Temporal & Risk Queries ───────────────────────────────────────────────────

# Retrieve edges with temporal validity for a given date.
# Parameters: as_of_date (str ISO format), kpi_id (str)
TEMPORAL_VALIDITY_QUERY = """
MATCH path = (cause:CausalDriver)-[r:CAUSES|CONTRIBUTES_TO*1..5]->(kpi:KPI {id: $kpi_id})
WHERE ALL(rel IN relationships(path) WHERE
    (rel.valid_from IS NULL OR rel.valid_from <= $as_of_date) AND
    (rel.valid_to IS NULL OR rel.valid_to >= $as_of_date)
)
RETURN [n IN nodes(path) | n.id] AS node_ids,
       length(path) AS hops
ORDER BY hops ASC
LIMIT 10
"""

# Retrieve risk nodes that can amplify a given driver.
# Parameters: driver_id (str)
RISK_AMPLIFIERS_QUERY = """
MATCH (risk:RiskNode)-[:AMPLIFIES|INCREASES_LIKELIHOOD]->(driver {id: $driver_id})
RETURN risk.id AS risk_id,
       risk.name AS risk_name,
       labels(risk) AS risk_labels,
       risk.risk_category AS risk_category
"""

# ── Ontology Metadata ─────────────────────────────────────────────────────────

# Get current ontology version metadata stored in the graph.
# Parameters: none
ONTOLOGY_VERSION_QUERY = """
MATCH (meta:OntologyMetadata)
RETURN meta.version AS version,
       meta.node_count AS node_count,
       meta.edge_count AS edge_count,
       meta.last_updated AS last_updated
ORDER BY meta.last_updated DESC
LIMIT 1
"""

# Count nodes and edges per label for health/stats reporting.
# Parameters: none
ONTOLOGY_STATS_QUERY = """
MATCH (n:OntologyNode)
RETURN n.label AS label, count(n) AS node_count
ORDER BY node_count DESC
"""

# ── Full Graph Export (for UI React Flow rendering) ───────────────────────────

# Return all nodes for the ontology graph explorer.
# Parameters: none
ALL_NODES_QUERY = """
MATCH (n:OntologyNode)
RETURN n.id AS id,
       n.name AS name,
       n.label AS label,
       n.description AS description,
       labels(n) AS all_labels
ORDER BY n.label, n.name
"""

# Return all edges for the ontology graph explorer.
# Parameters: none
ALL_EDGES_QUERY = """
MATCH (a:OntologyNode)-[r]->(b:OntologyNode)
RETURN a.id AS source,
       b.id AS target,
       type(r) AS type,
       r.confidence AS confidence,
       r.lag_days_min AS lag_days_min,
       r.lag_days_max AS lag_days_max,
       r.evidence_type AS evidence_type,
       r.ate_estimate AS ate_estimate
"""
