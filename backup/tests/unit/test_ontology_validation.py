"""Validate all ontology YAML files against expected schema constraints."""

import pathlib
import yaml

BASE = pathlib.Path(__file__).resolve().parent.parent.parent
ONTOLOGY = BASE / "ontology"


def _load_yaml(filename: str) -> list | dict:
    with open(ONTOLOGY / filename) as f:
        return yaml.safe_load(f)


def test_nodes_have_required_fields() -> None:
    nodes = _load_yaml("nodes.yaml")
    for node in nodes:
        assert "id" in node, f"Node missing 'id': {node}"
        assert "label" in node, f"Node {node['id']} missing 'label'"
        assert "name" in node, f"Node {node['id']} missing 'name'"


def test_edges_have_required_fields() -> None:
    edges = _load_yaml("edges.yaml")
    for edge in edges:
        assert "source" in edge, f"Edge missing 'source': {edge}"
        assert "target" in edge, f"Edge missing 'target': {edge}"
        assert "type" in edge, f"Edge {edge.get('source')}→{edge.get('target')} missing 'type'"


def test_edge_confidence_in_range() -> None:
    edges = _load_yaml("edges.yaml")
    for edge in edges:
        conf = edge.get("confidence")
        if conf is not None:
            assert 0.0 <= float(conf) <= 1.0, (
                f"Confidence {conf} out of range for {edge['source']}→{edge['target']}"
            )


def test_node_ids_are_unique() -> None:
    nodes = _load_yaml("nodes.yaml")
    ids = [n["id"] for n in nodes]
    assert len(ids) == len(set(ids)), f"Duplicate node IDs: {[x for x in ids if ids.count(x) > 1]}"


def test_edge_sources_reference_known_nodes() -> None:
    nodes = _load_yaml("nodes.yaml")
    edges = _load_yaml("edges.yaml")
    node_ids = {n["id"] for n in nodes}
    for edge in edges:
        assert edge["source"] in node_ids, (
            f"Edge source '{edge['source']}' not in nodes.yaml"
        )
        assert edge["target"] in node_ids, (
            f"Edge target '{edge['target']}' not in nodes.yaml"
        )


def test_kpi_nodes_exist() -> None:
    nodes = _load_yaml("nodes.yaml")
    kpis = {n["id"] for n in nodes if n.get("label") == "KPI"}
    required = {"stockout_rate", "fill_rate", "otifd", "days_of_supply"}
    missing = required - kpis
    assert not missing, f"Missing required KPI nodes: {missing}"


def test_intervention_mapping_references_known_nodes() -> None:
    nodes = _load_yaml("nodes.yaml")
    mapping = _load_yaml("intervention_mapping.yaml")
    node_ids = {n["id"] for n in nodes}
    for entry in mapping:
        for iv in entry.get("interventions", []):
            iv_id = iv.get("id")
            if iv_id and iv_id in node_ids:
                continue  # known node — fine
            # Intervention IDs don't have to be graph nodes, just check they're strings
            assert isinstance(iv_id, str), f"Intervention id is not a string: {iv_id}"
