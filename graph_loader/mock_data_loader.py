"""Load mock business-instance data into Neo4j.

Must run *after* `neo4j_loader.load_ontology` — the mock relationship file
references both new instance ids and existing ontology concept ids (e.g. a
`PurchaseOrder` `EVIDENCES` edge targets a `CausalDriver`), so the ontology
nodes must already be committed for `load_edges`'s referential-integrity
check to see them.

Reuses `neo4j_loader.load_nodes`/`load_edges` directly — the mock instance
YAML files are the same shape as the core ontology YAML, so no separate
Cypher-generation path is needed.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .neo4j_client import Neo4jClient
from .neo4j_loader import load_edges, load_nodes

logger = logging.getLogger(__name__)


def load_mock_data(
    client: Neo4jClient,
    mock_data_dir: Path,
    ontology_version: str = "2.0.0",
) -> dict[str, int]:
    """Upsert mock instance nodes and edges. Returns a summary dict."""
    nodes_file = mock_data_dir / "instance_nodes.yaml"
    edges_file = mock_data_dir / "instance_edges.yaml"
    if not nodes_file.exists():
        raise FileNotFoundError(
            f"Mock data nodes file not found: {nodes_file}. "
            f"Run `python -m graph_loader.mock_data_generator` first."
        )

    node_count = load_nodes(client, nodes_file, ontology_version)

    edge_count = skipped = 0
    if edges_file.exists():
        edge_count, skipped = load_edges(client, edges_file, ontology_version)

    logger.info(
        "Mock data load complete: %d nodes, %d edges, %d skipped",
        node_count, edge_count, skipped,
    )
    return {"node_count": node_count, "edge_count": edge_count, "skipped_edge_count": skipped}


if __name__ == "__main__":
    import sys

    from config.settings import get_settings

    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to load settings from .env — {exc}", file=sys.stderr)
        sys.exit(1)

    base_dir = Path(__file__).resolve().parent.parent
    mock_data_dir = base_dir / settings.ontology_dir / "mock_data"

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
            print(f"ERROR: Neo4j health check failed for {settings.neo4j_uri}", file=sys.stderr)
            sys.exit(1)
        summary = load_mock_data(client, mock_data_dir, settings.ontology_version)
        print(summary)
    finally:
        if client is not None:
            client.close()
