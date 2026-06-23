"""Unit tests for RCA context packing."""

from graph_loader.networkx_loader import build_graph
from graphrag_service.path_retriever import find_causal_paths
from graphrag_service.path_scorer import score_path
from graphrag_service.context_packer import pack_path, OntologyMappings


def test_pack_path_contains_features():
    import pathlib
    base_dir = pathlib.Path(__file__).resolve().parent.parent
    G = build_graph(base_dir / "ontology" / "nodes.yaml", base_dir / "ontology" / "edges.yaml")
    mappings = OntologyMappings()
    paths = find_causal_paths(G, "stockout_rate", max_depth=4, max_paths=1)
    assert paths
    path = paths[0]
    sc = score_path(G, path)
    retrieved = pack_path(path, G, mappings, sc)
    # Should include required features for the upstream driver and mediators
    assert retrieved.required_features
    # Should include at least one gold table
    assert retrieved.gold_tables
    # Should include interventions for the first driver if defined
    # For supplier_lead_time_delay, expect expedite_po
    if path[0] == "supplier_lead_time_delay":
        assert "expedite_po" in retrieved.linked_interventions