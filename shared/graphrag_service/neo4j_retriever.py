"""Cypher-based causal path retrieval from Neo4j.

Uses the parameterized templates from cypher_templates.py.
Returns paths in the same list-of-node-IDs format as path_retriever.py
so the rest of the pipeline is agnostic to the backend.
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)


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
    from .cypher_templates import CAUSAL_PATH_QUERY, TEMPORAL_VALIDITY_QUERY

    query = TEMPORAL_VALIDITY_QUERY if as_of_date else CAUSAL_PATH_QUERY
    params: dict = {"kpi_id": target_kpi, "max_depth": max_depth, "limit": max_paths}
    if as_of_date:
        params["as_of_date"] = as_of_date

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
