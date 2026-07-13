"""Integration tests against a live Neo4j instance.

Skipped automatically if Neo4j is unreachable (see the `neo4j_client`
fixture in tests/conftest.py). These tests write to whatever database
`.env` points at — point it at a dev/scratch database, never production.
"""

from __future__ import annotations

import pathlib

import pytest

from graph_loader.neo4j_loader import load_ontology
from graph_loader.validate_neo4j_graph import run_validation

pytestmark = pytest.mark.neo4j

ONTOLOGY_DIR = pathlib.Path(__file__).resolve().parent.parent.parent / "ontology"


def _distinct_node_and_edge_counts(client) -> tuple[int, int]:
    nodes = client.run_query("MATCH (n:GraphNode) RETURN count(DISTINCT n.id) AS c", {})[0]["c"]
    edges = client.run_query("MATCH ()-[r]->() RETURN count(r) AS c", {})[0]["c"]
    return nodes, edges


def test_load_ontology_is_idempotent(neo4j_client) -> None:
    summary_1 = load_ontology(neo4j_client, ONTOLOGY_DIR, ontology_version="2.0.0")
    counts_1 = _distinct_node_and_edge_counts(neo4j_client)

    summary_2 = load_ontology(neo4j_client, ONTOLOGY_DIR, ontology_version="2.0.0")
    counts_2 = _distinct_node_and_edge_counts(neo4j_client)

    assert summary_1["node_count"] == summary_2["node_count"]
    assert summary_1["edge_count"] == summary_2["edge_count"]
    assert counts_1 == counts_2, "Re-running the loader must not change node/edge counts"


def test_validate_neo4j_graph_passes_after_load(neo4j_client) -> None:
    load_ontology(neo4j_client, ONTOLOGY_DIR, ontology_version="2.0.0")
    passed, failures = run_validation(neo4j_client, ONTOLOGY_DIR)
    assert passed, f"Validation failed: {failures}"
