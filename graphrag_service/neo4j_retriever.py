"""Cypher-based causal path retrieval from Neo4j.

Uses the parameterized templates from cypher_templates.py.
Returns paths in the same list-of-node-IDs format as path_retriever.py
so the rest of the pipeline is agnostic to the backend.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import networkx as nx

logger = logging.getLogger(__name__)


def _jsonable(value: Any) -> Any:
    """Convert Neo4j driver temporal types to plain JSON-safe values.

    The driver returns `neo4j.time.DateTime`/`Date`/`Time`/`Duration`
    objects for Cypher `datetime()`/`date()` properties (e.g. the
    `updated_at` stamp every loader sets) — FastAPI's default JSON
    encoder can't serialize these, so they must become plain strings
    before entering the in-memory graph.
    """
    if hasattr(value, "iso_format"):
        return value.iso_format()
    return value


def fetch_ontology_graph(
    neo4j_client,
    nodes_source_file: str = "nodes.yaml",
    edges_source_file: str = "edges.yaml",
) -> nx.DiGraph:
    """Build the in-memory ontology graph by querying live Neo4j.

    Neo4j is the single source of truth for graph data — there is no
    YAML/NetworkX fallback here. Scoped by `source_file` to the same
    nodes.yaml/edges.yaml ontology the graph previously read from local
    YAML, so every downstream consumer (path scoring, hop-depth
    explanation, context packing, the `/v1/graph/*` and
    `/v1/settings/ontology-info` endpoints) sees an identically-shaped
    graph — just sourced live instead of from a file on disk. Exceptions
    propagate; callers must not silently substitute stale local data.
    """
    from .cypher_templates import ONTOLOGY_GRAPH_EDGES_QUERY, ONTOLOGY_GRAPH_NODES_QUERY

    G: nx.DiGraph = nx.DiGraph()

    node_rows = neo4j_client.run_query(ONTOLOGY_GRAPH_NODES_QUERY, {"source_file": nodes_source_file})
    for row in node_rows:
        props = {k: _jsonable(v) for k, v in row["props"].items()}
        node_id = props.pop("id", None) or row["id"]
        G.add_node(node_id, **props)

    edge_rows = neo4j_client.run_query(ONTOLOGY_GRAPH_EDGES_QUERY, {"source_file": edges_source_file})
    for row in edge_rows:
        props = {k: _jsonable(v) for k, v in row["props"].items()}
        props["type"] = row["rel_type"]
        G.add_edge(row["source"], row["target"], **props)

    logger.info(
        "Built ontology graph from live Neo4j: %d nodes, %d edges",
        G.number_of_nodes(), G.number_of_edges(),
    )
    return G


def find_causal_paths_neo4j(
    neo4j_client,
    target_kpi: str,
    max_depth: int = 5,
    max_paths: int = 5,
    as_of_date: Optional[str] = None,
) -> list[list[str]]:
    """Retrieve causal paths from Neo4j using Cypher traversal.

    Args:
        neo4j_client: A Neo4jClient instance.
        target_kpi: Node ID of the target KPI.
        max_depth: Maximum causal hops upstream.
        max_paths: Maximum paths to return.
        as_of_date: ISO date string for temporal validity filtering.

    Returns:
        List of paths as lists of node IDs (cause → effect order).
    """
    from .cypher_templates import build_causal_path_query, build_temporal_validity_query

    # max_depth controls a variable-length relationship bound, which Cypher
    # does not allow to be parameterized — the builders validate/clamp it
    # and interpolate it as a literal integer into the query text itself.
    if as_of_date:
        query = build_temporal_validity_query(max_depth)
        params: dict = {"kpi_id": target_kpi, "as_of_date": as_of_date, "limit": max_paths}
    else:
        query = build_causal_path_query(max_depth)
        params = {"kpi_id": target_kpi, "limit": max_paths}

    try:
        records = neo4j_client.run_query(query, params)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Neo4j path query failed, falling back to NetworkX: %s", exc)
        return []

    paths = []
    for record in records:
        node_ids = record.get("node_ids") or []
        if node_ids and len(node_ids) >= 2:
            paths.append(list(node_ids))

    logger.debug("Neo4j returned %d causal paths for KPI=%s", len(paths), target_kpi)
    return paths[:max_paths]
