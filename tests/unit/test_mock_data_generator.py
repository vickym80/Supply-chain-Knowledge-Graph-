"""Tests for graph_loader.mock_data_generator.

Verifies determinism (required for the idempotent-load guarantee to
extend to generated mock data), exact counts per label, and that
generated edges only ever reference ids that actually exist (either in
the mock data itself or in the core ontology).
"""

from __future__ import annotations

from graph_loader.generate_cypher import load_all_ontology_nodes
from graph_loader.mock_data_generator import ENTRIES_PER_LABEL, generate_mock_data


def test_generate_mock_data_is_deterministic() -> None:
    nodes_1, edges_1 = generate_mock_data()
    nodes_2, edges_2 = generate_mock_data()
    assert nodes_1 == nodes_2
    assert edges_1 == edges_2


def test_generate_mock_data_produces_exactly_100_per_label() -> None:
    nodes, _ = generate_mock_data()
    by_label: dict[str, int] = {}
    for node in nodes:
        by_label[node["label"]] = by_label.get(node["label"], 0) + 1
    expected_labels = {
        "Customer", "PurchaseOrder", "InventorySnapshot",
        "DemandForecastSnapshot", "Shipment", "KPIObservation",
    }
    assert set(by_label) == expected_labels
    for label in expected_labels:
        assert by_label[label] == ENTRIES_PER_LABEL


def test_generate_mock_data_node_ids_are_unique() -> None:
    nodes, _ = generate_mock_data()
    ids = [n["id"] for n in nodes]
    assert len(ids) == len(set(ids))


def test_generate_mock_data_edges_reference_existing_ids(ontology_dir) -> None:
    nodes, edges = generate_mock_data()
    mock_ids = {n["id"] for n in nodes}
    ontology_ids = {n["id"] for n in load_all_ontology_nodes(ontology_dir)}
    known_ids = mock_ids | ontology_ids

    dangling = [
        (e["source"], e["type"], e["target"])
        for e in edges
        if e["source"] not in known_ids or e["target"] not in known_ids
    ]
    assert dangling == []


def test_generate_mock_data_evidence_edges_target_real_causal_driver_ids(ontology_dir) -> None:
    _, edges = generate_mock_data()
    ontology_ids = {n["id"] for n in load_all_ontology_nodes(ontology_dir)}
    evidence_edges = [e for e in edges if e["type"] == "EVIDENCES"]
    assert len(evidence_edges) > 0
    for edge in evidence_edges:
        assert edge["target"] in ontology_ids
