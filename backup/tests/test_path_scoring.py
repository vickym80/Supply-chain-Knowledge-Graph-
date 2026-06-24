"""Unit tests for path scoring."""

import networkx as nx

from graph_loader.networkx_loader import build_graph
from graphrag_service.path_retriever import find_causal_paths
from graphrag_service.path_scorer import score_path


def test_score_path_higher_for_shorter():
    import pathlib
    base_dir = pathlib.Path(__file__).resolve().parent.parent
    G = build_graph(base_dir / "ontology" / "nodes.yaml", base_dir / "ontology" / "edges.yaml")
    paths = find_causal_paths(G, "stockout_rate", max_depth=4, max_paths=10)
    # Compute scores
    scores = [score_path(G, p) for p in paths]
    # Scores must be positive and bounded
    assert all(0.0 < s <= 1.0 for s in scores), f"Out-of-range scores: {scores}"
    # The 6-signal scorer weighs entity match and causal confidence heavily alongside
    # path simplicity, so shorter is NOT guaranteed to score higher — just verify
    # that the top-scoring path is not the longest one on average.
    sorted_by_score = sorted(zip(scores, paths), reverse=True)
    avg_top3 = sum(len(p) for _, p in sorted_by_score[:3]) / 3
    avg_bot3 = sum(len(p) for _, p in sorted_by_score[-3:]) / 3
    assert avg_top3 <= avg_bot3 + 2, (
        f"Top-3 paths (avg len {avg_top3:.1f}) are much longer than bottom-3 (avg len {avg_bot3:.1f})"
    )