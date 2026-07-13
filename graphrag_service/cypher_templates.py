"""Parameterized Cypher query templates for Neo4j.

All templates use ``$param`` placeholders — never f-string interpolation —
to prevent Cypher injection, **except** variable-length relationship
bounds (``*1..N``), which Cypher does not allow to be parameterized at
all — only integer literals are legal there. For the four queries that
need a caller-supplied traversal depth, use the ``build_*`` functions
below: they validate/clamp the requested depth to a safe integer range
and interpolate it as a literal, while every other value in the query
remains a bound ``$parameter``.

Usage::

    from graphrag_service.cypher_templates import build_causal_path_query
    query = build_causal_path_query(max_depth=4)
    records = neo4j_client.run_query(query, {"kpi_id": "stockout_rate", "limit": 5})
"""

from __future__ import annotations

MIN_DEPTH = 1
MAX_DEPTH = 10

# Causal edge types traversed when walking from a CausalDriver to a KPI.
# Matches path_retriever.VALID_CAUSAL_EDGE_TYPES so NetworkX- and
# Neo4j-sourced paths in hybrid_retriever.py traverse the same logical
# edge set.
CAUSAL_EDGE_TYPES = "CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES"


def _clamp_depth(max_depth: int) -> int:
    """Validate and clamp a caller-supplied depth to a safe integer range.

    Cypher forbids parameters inside variable-length relationship bounds
    (``*1..$max_depth`` is a syntax error), so this value must be
    interpolated as a literal — clamping first prevents an unbounded or
    malformed depth from producing a pathological query.
    """
    return max(MIN_DEPTH, min(int(max_depth), MAX_DEPTH))


# ── Path Traversal ────────────────────────────────────────────────────────────

def build_causal_path_query(max_depth: int) -> str:
    """Causal paths from any CausalDriver to a target KPI.

    Parameters at call time: kpi_id (str), limit (int).
    """
    depth = _clamp_depth(max_depth)
    return f"""
MATCH path = (cause:CausalDriver)-[:{CAUSAL_EDGE_TYPES}*1..{depth}]->
             (kpi:KPI {{id: $kpi_id}})
WHERE ALL(r IN relationships(path) WHERE r.is_validated IS NULL OR r.is_validated = true)
  AND ALL(r IN relationships(path) WHERE r.valid_to IS NULL OR r.valid_to > datetime())
WITH path,
     reduce(score = 0.0, r IN relationships(path) | score + coalesce(r.confidence, 0.5)) AS raw_score,
     length(path) AS hops
RETURN [n IN nodes(path) | n.id] AS node_ids,
       [r IN relationships(path) | {{
           type: type(r),
           confidence: r.confidence,
           lag_min: r.lag_days_min,
           lag_max: r.lag_days_max,
           evidence_type: r.evidence_type,
           ate_estimate: r.ate_estimate
       }}] AS edges,
       raw_score / hops AS avg_confidence_score,
       hops
ORDER BY avg_confidence_score DESC
LIMIT $limit
"""


def build_full_causal_path_query(max_depth: int) -> str:
    """All causal paths to a KPI, including intermediate mediator nodes.

    Parameters at call time: kpi_id (str), limit (int).
    """
    depth = _clamp_depth(max_depth)
    return f"""
MATCH path = (cause)-[:{CAUSAL_EDGE_TYPES}*1..{depth}]->
             (kpi:KPI {{id: $kpi_id}})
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


def build_kpi_drivers_query(max_depth: int) -> str:
    """All CausalDrivers that can reach a given KPI within max_depth hops.

    Parameters at call time: kpi_id (str).
    """
    depth = _clamp_depth(max_depth)
    return f"""
MATCH (driver:CausalDriver)-[:{CAUSAL_EDGE_TYPES}*1..{depth}]->
      (kpi:KPI {{id: $kpi_id}})
RETURN DISTINCT driver.id AS driver_id,
                driver.name AS driver_name,
                driver.domain AS domain,
                driver.rca_relevance AS rca_relevance
ORDER BY driver.rca_relevance DESC, driver.name
"""


def build_temporal_validity_query(max_depth: int) -> str:
    """Causal paths filtered by temporal validity as of a given date.

    Parameters at call time: kpi_id (str), as_of_date (str, ISO format), limit (int).
    """
    depth = _clamp_depth(max_depth)
    return f"""
MATCH path = (cause:CausalDriver)-[r:{CAUSAL_EDGE_TYPES}*1..{depth}]->(kpi:KPI {{id: $kpi_id}})
WHERE ALL(rel IN relationships(path) WHERE
    (rel.valid_from IS NULL OR rel.valid_from <= $as_of_date) AND
    (rel.valid_to IS NULL OR rel.valid_to >= $as_of_date)
)
RETURN [n IN nodes(path) | n.id] AS node_ids,
       length(path) AS hops
ORDER BY hops ASC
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

# ── Instance Evidence Queries (Milestone 2 mock data) ─────────────────────────

# Aggregate evidence counts per driver/mediator — powers the Graph
# Explorer's "Investigation Surface" mode, distinguishing evidence-backed
# nodes from purely theoretical ontology entries. Parameters: none
EVIDENCE_SUMMARY_QUERY = """
MATCH (evidence:InstanceRecord)-[:EVIDENCES]->(driver)
RETURN driver.id AS driver_id,
       count(evidence) AS evidence_count,
       max(evidence.date) AS latest_date
ORDER BY evidence_count DESC
"""

# Dated evidence records that manifest a given causal driver/mediator.
# Parameters: driver_id (str)
DRIVER_EVIDENCE_QUERY = """
MATCH (evidence:InstanceRecord)-[e:EVIDENCES]->(driver {id: $driver_id})
RETURN evidence.id AS evidence_id,
       labels(evidence) AS evidence_labels,
       e.evidence_type AS evidence_type,
       e.observed_value AS observed_value,
       e.threshold_value AS threshold_value,
       e.severity AS severity,
       e.confidence AS confidence,
       e.date AS date
ORDER BY e.date DESC
"""

# Concrete, dated evidence chains reaching a KPI — evidence -[:EVIDENCES]->
# driver -[causal edges]-> KPI. This is the query behind
# `graph_loader.validate_neo4j_graph.check_evidence_linked_chains`.
# Parameters: kpi_id (str), limit (int)
EVIDENCE_LINKED_PATH_QUERY = f"""
MATCH (evidence:InstanceRecord)-[:EVIDENCES]->(driver)
MATCH path = (driver)-[:{CAUSAL_EDGE_TYPES}*0..5]->(kpi:KPI {{id: $kpi_id}})
RETURN evidence.id AS evidence_id,
       evidence.date AS evidence_date,
       [n IN nodes(path) | n.id] AS chain,
       length(path) AS hops
ORDER BY evidence.date DESC
LIMIT $limit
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

# ── Risk Queries ───────────────────────────────────────────────────────────────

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
MATCH (n:GraphNode)
RETURN n.label AS label, count(n) AS node_count
ORDER BY node_count DESC
"""

# ── Ontology Graph Export (single source of truth for the in-memory graph
# used by /v1/graph/*, /v1/settings/ontology-info, and every RCA retrieval/
# scoring stage — scoped by `source_file` to the same nodes.yaml/edges.yaml
# ontology previously read from local YAML, now read live from Neo4j
# instead) ─────────────────────────────────────────────────────────────────

# Parameters: source_file (str, e.g. "nodes.yaml")
ONTOLOGY_GRAPH_NODES_QUERY = """
MATCH (n:GraphNode {source_file: $source_file})
RETURN n.id AS id, properties(n) AS props
ORDER BY n.id
"""

# Parameters: source_file (str, e.g. "edges.yaml")
#
# The valid_to filter excludes edge versions superseded by the batch ATE
# re-estimation job (rca_agent/batch_reestimation.py + graph_loader/
# ate_writeback.py): that job never overwrites an edge in place, it closes
# the old version (valid_to = now()) and creates a new one, so without this
# filter both versions would be returned for the same (source, target) pair
# and silently collapse into one arbitrary NetworkX edge. Hand-authored
# ontology edges never set valid_to, so this is a no-op for them.
ONTOLOGY_GRAPH_EDGES_QUERY = """
MATCH (s:GraphNode)-[r]->(t:GraphNode)
WHERE r.source_file = $source_file
  AND (r.valid_to IS NULL OR r.valid_to > datetime())
RETURN s.id AS source, t.id AS target, type(r) AS rel_type, properties(r) AS props
ORDER BY s.id, t.id
"""
