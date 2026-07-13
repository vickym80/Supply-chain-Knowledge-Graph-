"""Versioned ATE write-back for the batch re-estimation job.

Writes a new edge *version* rather than overwriting the current one in
place: the existing live edge (``valid_to IS NULL``) gets ``valid_to =
datetime()``, and a new relationship of the same type is created with
``valid_from = datetime()`` carrying the new ``ate_estimate``/confidence
interval/``confidence``/``provenance``. History is preserved and queryable
via ``valid_from``/``valid_to`` — this reuses the fields ``ontology/edges.yaml``
already defines (see its header comment) but that nothing wrote to before
this module existed; no schema change was needed.

The new version keeps ``source_file: "edges.yaml"`` so it stays visible to
``ONTOLOGY_GRAPH_EDGES_QUERY`` (see ``graphrag_service/cypher_templates.py``,
which now filters superseded versions via ``valid_to``).

Only ``rca_agent.batch_reestimation`` should call this — never the
per-request RCA path (see that module's docstring for why a single
incident's estimate must not update the canonical prior).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, List, Optional

from .neo4j_client import Neo4jClient
from .schema_taxonomy import GRAPH_NODE_LABEL

logger = logging.getLogger(__name__)


def _fetch_current_edge(client: Neo4jClient, source: str, target: str) -> Optional[dict[str, Any]]:
    rows = client.run_query(
        f"""
        MATCH (s:{GRAPH_NODE_LABEL} {{id: $source}})-[r]->(t:{GRAPH_NODE_LABEL} {{id: $target}})
        WHERE r.valid_to IS NULL
        RETURN type(r) AS rel_type, properties(r) AS props
        LIMIT 1
        """,
        {"source": source, "target": target},
    )
    return rows[0] if rows else None


def write_back_ate(
    client: Neo4jClient,
    source: str,
    target: str,
    ate_estimate: float,
    ate_ci: List[float],
    confidence: float,
    provenance_note: str,
    ontology_version: str = "2.0.0",
) -> bool:
    """Close out the current live edge and create a new versioned one
    carrying the re-estimated ATE. Returns False if there was no current
    (``valid_to IS NULL``) edge to version — e.g. the edge id changed or
    was removed from the ontology since the graph was last read."""
    current = _fetch_current_edge(client, source, target)
    if current is None:
        logger.warning("write_back_ate: no live edge %s -> %s to version", source, target)
        return False

    rel_type = current["rel_type"]
    new_props = dict(current["props"])
    new_props.update({
        "id": f"{source}::{rel_type}::{target}::batch::{uuid.uuid4().hex[:12]}",
        "ate_estimate": ate_estimate,
        "ate_ci_lower": ate_ci[0],
        "ate_ci_upper": ate_ci[1],
        "confidence": confidence,
        "provenance": provenance_note,
        "is_validated": True,
        "ontology_version": ontology_version,
        "source_file": "edges.yaml",
    })
    new_props.pop("valid_to", None)

    # rel_type is interpolated rather than parameterized because Cypher does
    # not allow parameterizing relationship types — same pattern already
    # used in cypher_generator.py's MERGE builders. Always a taxonomy value
    # read back from an existing relationship, never raw user input.
    client.run_write(
        f"""
        MATCH (:{GRAPH_NODE_LABEL} {{id: $source}})-[r:{rel_type}]->(:{GRAPH_NODE_LABEL} {{id: $target}})
        WHERE r.valid_to IS NULL
        SET r.valid_to = datetime()
        """,
        {"source": source, "target": target},
    )
    client.run_write(
        f"""
        MATCH (s:{GRAPH_NODE_LABEL} {{id: $source}}), (t:{GRAPH_NODE_LABEL} {{id: $target}})
        CREATE (s)-[r2:{rel_type}]->(t)
        SET r2 = $props, r2.valid_from = datetime(), r2.updated_at = datetime()
        """,
        {"source": source, "target": target, "props": new_props},
    )
    logger.info(
        "ATE write-back: %s -[%s]-> %s new ate_estimate=%.4f (%s)",
        source, rel_type, target, ate_estimate, provenance_note,
    )
    return True
