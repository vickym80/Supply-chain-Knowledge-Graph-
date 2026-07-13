"""Unit tests for graph_loader.cypher_generator — no live Neo4j needed."""

from graph_loader.cypher_generator import (
    build_edge_merge_statements,
    build_node_merge_statements,
    group_edges_by_type,
    group_nodes_by_label,
    neo4j_labels_for,
    render_constraints_script,
    render_map_literal,
    render_ontology_edges_script,
    render_ontology_nodes_script,
    to_cypher_literal,
)
from graph_loader.schema_taxonomy import relationship_id


def test_to_cypher_literal_escapes_quotes_and_backslashes() -> None:
    assert to_cypher_literal('He said "hi"') == '"He said \\"hi\\""'
    assert to_cypher_literal("C:\\path") == '"C:\\\\path"'
    assert to_cypher_literal(None) == "null"
    assert to_cypher_literal(True) == "true"
    assert to_cypher_literal(False) == "false"
    assert to_cypher_literal(3) == "3"
    assert to_cypher_literal(0.5) == "0.5"
    assert to_cypher_literal(["a", "b"]) == '["a", "b"]'


def test_to_cypher_literal_bool_before_int_check() -> None:
    # bool is a subclass of int in Python — must render as true/false, not 1/0.
    assert to_cypher_literal(True) != "1"


def test_render_map_literal_shape() -> None:
    literal = render_map_literal({"id": "x", "confidence": 0.8, "flag": True})
    assert literal == '{id: "x", confidence: 0.8, flag: true}'


def test_neo4j_labels_for_simple_label() -> None:
    assert neo4j_labels_for("KPI") == ["GraphNode", "KPI"]


def test_neo4j_labels_for_intermediate_factor_gets_causal_mediator_alias() -> None:
    labels = neo4j_labels_for("IntermediateFactor")
    assert labels == ["GraphNode", "CausalMediator", "IntermediateFactor"]


def test_neo4j_labels_for_risk_node_gets_risknode_alias() -> None:
    labels = neo4j_labels_for("GeopoliticalRisk")
    assert labels == ["GraphNode", "GeopoliticalRisk", "RiskNode"]


def test_group_nodes_by_label_skips_missing_id() -> None:
    nodes = [{"id": "a", "label": "KPI"}, {"label": "KPI"}, {"id": "b", "label": "SKU"}]
    grouped = group_nodes_by_label(nodes)
    assert set(grouped) == {"KPI", "SKU"}
    assert len(grouped["KPI"]) == 1


def test_group_edges_by_type_skips_dangling_edges() -> None:
    edges = [
        {"source": "a", "target": "b", "type": "CAUSES"},
        {"source": "a", "target": "missing", "type": "CAUSES"},
        {"source": "missing", "target": "b", "type": "CAUSES"},
    ]
    grouped, skipped = group_edges_by_type(edges, known_ids={"a", "b"})
    assert len(grouped["CAUSES"]) == 1
    assert grouped["CAUSES"][0]["id"] == relationship_id("a", "CAUSES", "b")
    assert len(skipped) == 2
    assert all("dangling" in s["reason"] for s in skipped)


def test_render_ontology_edges_script_lists_skipped_edges_visibly() -> None:
    edges = [{"source": "a", "target": "ghost", "type": "CAUSES"}]
    script, skipped = render_ontology_edges_script(edges, known_ids={"a"}, ontology_version="2.0.0")
    assert len(skipped) == 1
    assert "// SKIPPED: a -[CAUSES]-> ghost" in script


def test_render_ontology_nodes_script_is_parameterless_and_valid_shape() -> None:
    nodes = [{"id": "k1", "label": "KPI", "name": "K1", "description": "d", "directionality": "lower_is_better"}]
    script = render_ontology_nodes_script(nodes, ontology_version="2.0.0")
    assert "$" not in script  # no leftover parameters — fully literal
    assert "MERGE (n:GraphNode:KPI {id: row.id})" in script
    assert 'n.ontology_version = "2.0.0"' in script


def test_render_constraints_script_covers_indexed_labels() -> None:
    script = render_constraints_script()
    assert "CREATE CONSTRAINT graph_node_id_unique" in script
    assert "FOR (n:KPI) ON (n.id)" in script
    assert "CREATE FULLTEXT INDEX entity_name_fts" in script


def test_build_node_merge_statements_batches_per_label_with_params() -> None:
    nodes = [
        {"id": "k1", "label": "KPI", "name": "K1"},
        {"id": "k2", "label": "KPI", "name": "K2"},
        {"id": "s1", "label": "SKU", "name": "S1"},
    ]
    statements = build_node_merge_statements(nodes, ontology_version="2.0.0", source_file="nodes.yaml")
    assert len(statements) == 2  # one batch per label
    cyphers = {cypher for cypher, _ in statements}
    assert any("KPI" in c for c in cyphers)
    assert any("SKU" in c for c in cyphers)
    for cypher, params in statements:
        assert "$rows" in cypher
        assert isinstance(params["rows"], list)


def test_build_edge_merge_statements_returns_skipped_separately() -> None:
    edges = [
        {"source": "a", "target": "b", "type": "CAUSES", "confidence": 0.9},
        {"source": "a", "target": "ghost", "type": "CAUSES"},
    ]
    statements, skipped = build_edge_merge_statements(edges, known_ids={"a", "b"}, ontology_version="2.0.0", source_file="edges.yaml")
    assert len(statements) == 1
    assert len(skipped) == 1
    cypher, params = statements[0]
    assert "MATCH (s:GraphNode {id: row.source})" in cypher
    assert params["rows"][0]["id"] == relationship_id("a", "CAUSES", "b")
