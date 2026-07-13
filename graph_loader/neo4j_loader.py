"""Neo4j ontology loader.

Reads YAML ontology files and upserts nodes and edges into Neo4j using
MERGE semantics so the operation is idempotent — running it twice does
not create duplicates. Each node/edge carries `ontology_version`,
`source_file`, and `updated_at` metadata properties for migration tracking.

The actual Cypher is built by `cypher_generator.py` — the same
grouping/id logic that produces the committed, reviewable scripts under
`cypher/` — so what this loader executes at runtime can never drift from
what's checked into the repo.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .cypher_generator import build_edge_merge_statements, build_node_merge_statements
from .neo4j_client import Neo4jClient
from .schema_taxonomy import GRAPH_NODE_LABEL
from .yaml_utils import load_yaml_list

logger = logging.getLogger(__name__)

# Optional ontology node-extension files, appended to nodes.yaml if present.
OPTIONAL_NODE_EXTENSIONS = ("risk_taxonomy.yaml", "logistics_network.yaml")


def _fetch_existing_node_ids(client: Neo4jClient) -> set[str]:
    rows = client.run_query(f"MATCH (n:{GRAPH_NODE_LABEL}) RETURN n.id AS id", {})
    return {r["id"] for r in rows if r.get("id")}


def load_node_records(
    client: Neo4jClient,
    nodes: list[dict[str, Any]],
    ontology_version: str,
    source_label: str,
) -> int:
    """Upsert an in-memory list of node dicts into Neo4j.

    The same idempotent MERGE builder used by the file-based ``load_nodes``
    — shared so the incremental sync job (which has no YAML file to read)
    gets the exact same upsert semantics as the one-shot ontology load.
    """
    valid_nodes = []
    for node in nodes:
        if not node.get("id"):
            logger.warning("Skipping node with no id: %s", node)
            continue
        valid_nodes.append(node)

    statements = build_node_merge_statements(valid_nodes, ontology_version, source_label)
    client.run_write_batch(statements)

    logger.info("Upserted %d nodes from %s (ontology v%s)", len(valid_nodes), source_label, ontology_version)
    return len(valid_nodes)


def load_edge_records(
    client: Neo4jClient,
    edges: list[dict[str, Any]],
    ontology_version: str,
    source_label: str,
    known_node_ids: set[str] | None = None,
) -> tuple[int, int]:
    """Upsert an in-memory list of edge dicts into Neo4j.

    Uses a deterministic `source::TYPE::target` relationship id as the
    MERGE key, so re-running is idempotent. Edges whose source or target
    id does not exist are skipped with a warning rather than silently
    dropped. Returns (loaded_count, skipped_count).
    """
    known_ids = known_node_ids if known_node_ids is not None else _fetch_existing_node_ids(client)

    statements, skipped = build_edge_merge_statements(edges, known_ids, ontology_version, source_label)
    for edge in skipped:
        logger.warning(
            "Skipping edge %s -[%s]-> %s (%s)",
            edge.get("source"), edge.get("type", "?"), edge.get("target"), edge["reason"],
        )

    client.run_write_batch(statements)
    loaded = sum(len(params["rows"]) for _, params in statements)

    logger.info(
        "Upserted %d edges, skipped %d dangling edge(s) from %s (ontology v%s)",
        loaded, len(skipped), source_label, ontology_version,
    )
    return loaded, len(skipped)


def load_nodes(
    client: Neo4jClient,
    nodes_file: Path,
    ontology_version: str = "2.0.0",
) -> int:
    """Upsert all nodes from a YAML node file into Neo4j.

    Returns the number of nodes processed.
    """
    nodes = load_yaml_list(nodes_file, required=True)
    return load_node_records(client, nodes, ontology_version, nodes_file.name)


def load_edges(
    client: Neo4jClient,
    edges_file: Path,
    ontology_version: str = "2.0.0",
    known_node_ids: set[str] | None = None,
) -> tuple[int, int]:
    """Upsert all edges from a YAML edge file into Neo4j.

    Returns (loaded_count, skipped_count).
    """
    edges = load_yaml_list(edges_file, required=True)
    return load_edge_records(client, edges, ontology_version, edges_file.name, known_node_ids)


def load_ontology(
    client: Neo4jClient,
    ontology_dir: Path,
    ontology_version: str = "2.0.0",
) -> dict[str, int]:
    """Full ontology load: schema + nodes + edges.

    Creates schema constraints first, then upserts nodes, then edges.
    Returns a summary dict with node_count, edge_count, skipped_edge_count.
    """
    client.create_schema_constraints()

    node_files = [ontology_dir / "nodes.yaml"]
    for extra in OPTIONAL_NODE_EXTENSIONS:
        path = ontology_dir / extra
        if path.exists():
            node_files.append(path)

    node_count = sum(load_nodes(client, f, ontology_version) for f in node_files)

    known_ids = _fetch_existing_node_ids(client)
    edge_files = [ontology_dir / "edges.yaml"]
    edge_results = [
        load_edges(client, f, ontology_version, known_node_ids=known_ids)
        for f in edge_files
        if f.exists()
    ]
    edge_count = sum(r[0] for r in edge_results)
    skipped_edge_count = sum(r[1] for r in edge_results)

    logger.info(
        "Ontology load complete: %d nodes, %d edges, %d skipped",
        node_count, edge_count, skipped_edge_count,
    )
    return {"node_count": node_count, "edge_count": edge_count, "skipped_edge_count": skipped_edge_count}


if __name__ == "__main__":
    import sys

    from config.settings import get_settings

    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to load settings from .env — {exc}", file=sys.stderr)
        sys.exit(1)

    client: Neo4jClient | None = None
    try:
        client = Neo4jClient(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password.get_secret_value(),
            database=settings.neo4j_database,
            max_pool_size=settings.neo4j_max_pool_size,
        )
        if not client.health_check():
            print(
                f"ERROR: Neo4j health check failed for {settings.neo4j_uri} "
                f"(db={settings.neo4j_database}). Verify the instance is running and "
                f"NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD in .env are correct.",
                file=sys.stderr,
            )
            sys.exit(1)
        summary = load_ontology(client, Path(settings.ontology_dir), settings.ontology_version)
        print(summary)
    finally:
        if client is not None:
            client.close()
