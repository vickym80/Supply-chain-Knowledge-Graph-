"""Unit tests for graph_loader.neo4j_loader using a fake in-memory client.

No live Neo4j connection required — the fake client just records the
statements/params it would have executed.
"""

from __future__ import annotations

import pathlib

import pytest
import yaml

from graph_loader.neo4j_loader import load_edges, load_nodes, load_ontology


class FakeNeo4jClient:
    """Records write statements instead of executing them against a real DB."""

    def __init__(self, existing_ids: set[str] | None = None) -> None:
        self.batches: list[list[tuple[str, dict]]] = []
        self.write_calls: list[tuple[str, dict]] = []
        self._existing_ids = existing_ids or set()
        self.constraints_created = False

    def run_write_batch(self, statements: list[tuple[str, dict]]) -> None:
        self.batches.append(statements)
        # Simulate the effect: any node ids in "rows" become "known" for
        # subsequent run_query calls, mirroring a real MERGE.
        for _, params in statements:
            for row in params.get("rows", []):
                if "id" in row and "source" not in row:
                    self._existing_ids.add(row["id"])

    def run_write(self, cypher: str, parameters: dict | None = None) -> list[dict]:
        self.write_calls.append((cypher, parameters or {}))
        return []

    def run_query(self, cypher: str, parameters: dict | None = None) -> list[dict]:
        if "RETURN n.id AS id" in cypher:
            return [{"id": i} for i in self._existing_ids]
        return []

    def create_schema_constraints(self) -> None:
        self.constraints_created = True

    def close(self) -> None:
        pass


@pytest.fixture()
def tmp_ontology(tmp_path: pathlib.Path) -> pathlib.Path:
    nodes = [
        {"id": "kpi_a", "label": "KPI", "name": "KPI A", "description": "d", "directionality": "lower_is_better"},
        {"id": "driver_a", "label": "CausalDriver", "name": "Driver A", "description": "d", "domain": "x", "rca_relevance": "high"},
    ]
    edges = [
        {"source": "driver_a", "target": "kpi_a", "type": "CAUSES", "confidence": 0.9},
        {"source": "driver_a", "target": "ghost_node", "type": "CAUSES", "confidence": 0.5},
    ]
    (tmp_path / "nodes.yaml").write_text(yaml.dump(nodes), encoding="utf-8")
    (tmp_path / "edges.yaml").write_text(yaml.dump(edges), encoding="utf-8")
    return tmp_path


def test_load_nodes_batches_writes(tmp_ontology: pathlib.Path) -> None:
    client = FakeNeo4jClient()
    count = load_nodes(client, tmp_ontology / "nodes.yaml", ontology_version="2.0.0")
    assert count == 2
    assert len(client.batches) == 1  # KPI and CausalDriver each get their own UNWIND statement in one batch call


def test_load_edges_skips_dangling_reference(tmp_ontology: pathlib.Path) -> None:
    client = FakeNeo4jClient(existing_ids={"kpi_a", "driver_a"})
    loaded, skipped = load_edges(client, tmp_ontology / "edges.yaml", ontology_version="2.0.0")
    assert loaded == 1
    assert skipped == 1


def test_load_ontology_creates_constraints_before_loading(tmp_ontology: pathlib.Path) -> None:
    client = FakeNeo4jClient()
    summary = load_ontology(client, tmp_ontology, ontology_version="2.0.0")
    assert client.constraints_created is True
    assert summary["node_count"] == 2
    assert summary["edge_count"] == 1
    assert summary["skipped_edge_count"] == 1


def test_load_nodes_skips_entries_with_no_id(tmp_path: pathlib.Path) -> None:
    nodes = [{"label": "KPI", "name": "no id here"}, {"id": "ok", "label": "KPI", "name": "fine"}]
    path = tmp_path / "nodes.yaml"
    path.write_text(yaml.dump(nodes), encoding="utf-8")
    client = FakeNeo4jClient()
    count = load_nodes(client, path, ontology_version="2.0.0")
    assert count == 1
