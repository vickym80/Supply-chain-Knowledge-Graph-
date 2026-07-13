"""Load ForecastProjection mock data into Neo4j.

Separate, manually-run counterpart to `mock_data_loader.py` — reuses the same
generic `neo4j_loader.load_nodes`/`load_edges` (which build MERGE statements
dynamically from whatever label/type values appear in the YAML, so no new
Cypher-generation code is needed for this new label). Not wired into
`load_all.py`, so that command's behavior stays unchanged.

Run as `python -m graph_loader.load_forecast_projections` after
`predictive_mock_data_generator` and after the core ontology + mock data are
already loaded (edges reference existing sku_id/dc_id/driver_id ontology nodes).
"""

from __future__ import annotations

import sys
from pathlib import Path

from .neo4j_client import Neo4jClient
from .neo4j_loader import load_edges, load_nodes


def load_forecast_projections(client: Neo4jClient, mock_data_dir: Path, ontology_version: str = "2.0.0") -> dict[str, int]:
    nodes_file = mock_data_dir / "forecast_projection_nodes.yaml"
    edges_file = mock_data_dir / "forecast_projection_edges.yaml"
    if not nodes_file.exists():
        raise FileNotFoundError(
            f"{nodes_file} not found. Run `python -m graph_loader.predictive_mock_data_generator` first."
        )

    node_count = load_nodes(client, nodes_file, ontology_version)
    edge_count, skipped = load_edges(client, edges_file, ontology_version)

    return {"node_count": node_count, "edge_count": edge_count, "skipped_edge_count": skipped}


if __name__ == "__main__":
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
        summary = load_forecast_projections(client, mock_data_dir, settings.ontology_version)
        print(summary)
    finally:
        if client is not None:
            client.close()
