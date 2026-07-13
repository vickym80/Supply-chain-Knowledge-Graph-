"""Tests for the new validate_graph.py checks introduced for the
Neo4j-native ontology conversion: duplicate relationship ids, dangling
edge references, approved label/relationship-type membership, and
required-property completeness. Also locks in that the real ontology/
directory passes every check cleanly.
"""

from __future__ import annotations

from graph_loader.generate_cypher import load_all_ontology_edges, load_all_ontology_nodes
from graph_loader.validate_graph import (
    validate_edges_reference_existing_nodes,
    validate_node_labels_approved,
    validate_relationship_types_approved,
    validate_required_properties,
    validate_unique_node_ids,
    validate_unique_relationship_ids,
)


def test_validate_unique_relationship_ids_detects_duplicate_triple() -> None:
    edges = [
        {"source": "a", "target": "b", "type": "CAUSES"},
        {"source": "a", "target": "b", "type": "CAUSES"},
    ]
    duplicates = validate_unique_relationship_ids(edges)
    assert duplicates == ["a::CAUSES::b"]


def test_validate_edges_reference_existing_nodes_flags_dangling() -> None:
    nodes = [{"id": "a"}, {"id": "b"}]
    edges = [{"source": "a", "target": "b", "type": "CAUSES"}, {"source": "a", "target": "ghost", "type": "CAUSES"}]
    missing = validate_edges_reference_existing_nodes(nodes, edges)
    assert missing == ["a -[CAUSES]-> ghost"]


def test_validate_node_labels_approved_flags_unknown_label() -> None:
    nodes = [{"id": "x", "label": "KPI"}, {"id": "y", "label": "NotARealLabel"}]
    invalid = validate_node_labels_approved(nodes)
    assert len(invalid) == 1
    assert "y" in invalid[0]


def test_validate_relationship_types_approved_flags_unknown_type() -> None:
    edges = [{"source": "a", "target": "b", "type": "CAUSES"}, {"source": "a", "target": "b", "type": "MADE_UP_TYPE"}]
    invalid = validate_relationship_types_approved(edges)
    assert len(invalid) == 1
    assert "MADE_UP_TYPE" in invalid[0]


def test_validate_required_properties_flags_missing_field() -> None:
    nodes = [{"id": "x", "label": "KPI", "name": "X"}]  # missing description/directionality
    violations = validate_required_properties(nodes)
    assert len(violations) == 1
    assert "x" in violations[0]


def test_validate_required_properties_passes_when_complete() -> None:
    nodes = [{
        "id": "x", "label": "KPI", "name": "X",
        "description": "d", "directionality": "lower_is_better",
    }]
    assert validate_required_properties(nodes) == []


def test_real_ontology_directory_passes_all_new_checks(ontology_dir) -> None:
    nodes = load_all_ontology_nodes(ontology_dir)
    edges = load_all_ontology_edges(ontology_dir)

    assert validate_unique_node_ids(nodes) == []
    assert validate_unique_relationship_ids(edges) == []
    assert validate_edges_reference_existing_nodes(nodes, edges) == []
    assert validate_node_labels_approved(nodes) == []
    assert validate_relationship_types_approved(edges) == []
    assert validate_required_properties(nodes) == []
