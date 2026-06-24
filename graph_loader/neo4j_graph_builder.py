"""Build a NetworkX DiGraph by reading live data from Neo4j.

The returned graph has exactly the same structure as ``networkx_loader.build_graph``
so all downstream modules (path_retriever, path_scorer, context_packer, RCA agent)
work without any modification.  Switching backends is purely an infrastructure
concern — the graph contract is unchanged.

Usage (via env var)::

    GRAPH_BACKEND=neo4j  # in .env — main.py picks this up automatically

Standalone smoke-test::

    python -m graph_loader.neo4j_graph_builder
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

import networkx as nx

from .neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

# ── Cypher queries ─────────────────────────────────────────────────────────────

_NODES_CYPHER = """
MATCH (n:OntologyNode)
RETURN
    n.id            AS id,
    properties(n)   AS props,
    labels(n)       AS node_labels
ORDER BY n.id
"""

_EDGES_CYPHER = """
MATCH (a:OntologyNode)-[r]->(b:OntologyNode)
RETURN
    a.id            AS src,
    b.id            AS tgt,
    type(r)         AS rel_type,
    properties(r)   AS props
ORDER BY a.id, b.id
"""


# ── Public builder ─────────────────────────────────────────────────────────────

def build_graph_from_neo4j(client: Neo4jClient) -> nx.DiGraph:
    """Fetch all ontology nodes and edges from Neo4j and return a DiGraph.

    Node attributes mirror the YAML properties: ``name``, ``label``,
    ``description``, ``category``, etc.

    Edge attributes include ``type`` (relationship type string), ``confidence``,
    ``ate_estimate``, ``lag_days_min``, ``lag_days_max``, ``is_validated``, etc.
    """
    G: nx.DiGraph = nx.DiGraph()

    # ── Nodes ────────────────────────────────────────────────────────────────
    node_records: list[dict[str, Any]] = client.run_query(_NODES_CYPHER)
    for rec in node_records:
        node_id = rec.get("id")
        if not node_id:
            continue

        props: dict[str, Any] = dict(rec.get("props") or {})
        props.pop("id", None)  # already the node key — don't duplicate in attrs

        # Derive the plain "label" (ontology category) from the Neo4j labels list.
        # Our loader always sets n.label as a property, so prefer that; fall back
        # to the first non-OntologyNode / non-RiskNode label otherwise.
        if "label" not in props:
            raw_labels: list[str] = rec.get("node_labels") or []
            skip = {"OntologyNode", "RiskNode"}
            derived = next((lb for lb in raw_labels if lb not in skip), None)
            if derived:
                props["label"] = derived

        G.add_node(node_id, **props)

    # ── Edges ─────────────────────────────────────────────────────────────────
    edge_records: list[dict[str, Any]] = client.run_query(_EDGES_CYPHER)
    for rec in edge_records:
        src = rec.get("src")
        tgt = rec.get("tgt")
        if not src or not tgt:
            continue

        attrs: dict[str, Any] = dict(rec.get("props") or {})
        # Ensure the relationship type is stored under the "type" key,
        # exactly as networkx_loader does for YAML edges.
        attrs["type"] = rec.get("rel_type", attrs.get("type", "RELATES_TO"))

        G.add_edge(src, tgt, **attrs)

    logger.info(
        "Neo4j graph loaded: %d nodes, %d edges",
        G.number_of_nodes(),
        G.number_of_edges(),
    )
    return G


# ── Cached singleton (used by main.py) ────────────────────────────────────────

@lru_cache(maxsize=1)
def _get_neo4j_client_singleton(
    uri: str,
    user: str,
    password: str,
    database: str,
    max_pool_size: int,
) -> Neo4jClient:
    """Return a single shared Neo4j driver for the process lifetime."""
    return Neo4jClient(
        uri=uri,
        user=user,
        password=password,
        database=database,
        max_pool_size=max_pool_size,
    )


def get_neo4j_client_from_settings() -> Neo4jClient:
    """Convenience factory that reads settings and returns a cached client."""
    from config.settings import get_settings
    s = get_settings()
    return _get_neo4j_client_singleton(
        uri=s.neo4j_uri,
        user=s.neo4j_user,
        password=s.neo4j_password.get_secret_value(),
        database=s.neo4j_database,
        max_pool_size=s.neo4j_max_pool_size,
    )


# ── ATE writeback ─────────────────────────────────────────────────────────────

def write_ate_to_edges(
    client: Neo4jClient,
    updates: list[dict[str, Any]],
) -> int:
    """Write ATE estimates back to Neo4j relationship properties.

    Each item in *updates* must contain:
        src (str)           — source node id
        tgt (str)           — target node id
        ate_estimate (float)
        ate_ci_lower (float)
        ate_ci_upper (float)
        p_value (float)
        updated_at (str)    — ISO timestamp

    The MERGE is done on (src)-[r]->(tgt) regardless of relationship type so we
    update whichever edge actually exists between those two nodes.

    Returns the number of edges updated.
    """
    import datetime

    if not updates:
        return 0

    cypher = (
        "MATCH (a {id: $src})-[r]->(b {id: $tgt}) "
        "SET r.ate_estimate = $ate, "
        "    r.ate_ci_lower = $ci_lower, "
        "    r.ate_ci_upper = $ci_upper, "
        "    r.p_value = $p_value, "
        "    r.ate_updated_at = $updated_at, "
        "    r.is_validated = true "
        "RETURN count(r) AS updated"
    )
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    total = 0
    for upd in updates:
        try:
            rows = client.run_write(
                cypher,
                {
                    "src": upd["src"],
                    "tgt": upd["tgt"],
                    "ate": float(upd.get("ate_estimate", 0.0)),
                    "ci_lower": float(upd.get("ate_ci_lower", 0.0)),
                    "ci_upper": float(upd.get("ate_ci_upper", 0.0)),
                    "p_value": float(upd.get("p_value", 1.0)),
                    "updated_at": ts,
                },
            )
            total += rows[0]["updated"] if rows else 0
        except Exception as exc:  # noqa: BLE001
            logger.warning("ATE writeback failed for edge %s→%s: %s", upd.get("src"), upd.get("tgt"), exc)

    logger.info("ATE written back to %d Neo4j edges", total)
    return total


# ── Standalone smoke-test ──────────────────────────────────────────────────────

if __name__ == "__main__":
    import os
    from dotenv import load_dotenv  # type: ignore[import]

    load_dotenv()
    _client = Neo4jClient(
        uri=os.environ["NEO4J_URI"],
        user=os.environ["NEO4J_USER"],
        password=os.environ["NEO4J_PASSWORD"],
        database=os.environ.get("NEO4J_DATABASE", "neo4j"),
    )
    _G = build_graph_from_neo4j(_client)
    print(f"Graph: {_G.number_of_nodes()} nodes, {_G.number_of_edges()} edges")
    label_counts: dict[str, int] = {}
    for _, _data in _G.nodes(data=True):
        lbl = _data.get("label", "<unknown>")
        label_counts[lbl] = label_counts.get(lbl, 0) + 1
    for lbl, cnt in sorted(label_counts.items()):
        print(f"  {lbl}: {cnt}")
    _client.close()
