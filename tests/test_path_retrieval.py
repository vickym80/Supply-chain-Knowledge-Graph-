"""Unit tests for causal path retrieval."""

import networkx as nx

from graph_loader.networkx_loader import build_graph
from graphrag_service.path_retriever import find_causal_paths


def test_find_causal_paths():
    # Load the graph from ontology files
    import pathlib
    base_dir = pathlib.Path(__file__).resolve().parent.parent
    G = build_graph(base_dir / "ontology" / "nodes.yaml", base_dir / "ontology" / "edges.yaml")
    paths = find_causal_paths(G, "stockout_rate", max_depth=6, max_paths=20)
    # Expect at least one path ending with the KPI
    assert any(path[-1] == "stockout_rate" for path in paths)
    # supplier_lead_time_delay → inbound_delay → … → stockout_rate is a 5-hop path
    assert any("supplier_lead_time_delay" in path for path in paths)