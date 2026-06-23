"""Unit tests for the 6-signal path scorer."""

import pathlib
import pytest
import networkx as nx

from graph_loader.networkx_loader import build_graph
from graphrag_service.path_scorer import (
    score_path,
    score_path_with_breakdown,
    PathScoringWeights,
)

BASE = pathlib.Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def G() -> nx.DiGraph:
    return build_graph(
        BASE / "ontology" / "nodes.yaml",
        BASE / "ontology" / "edges.yaml",
    )


@pytest.fixture(scope="module")
def stockout_paths(G: nx.DiGraph) -> list:
    from graphrag_service.path_retriever import find_causal_paths
    return find_causal_paths(G, "stockout_rate", max_depth=5, max_paths=10)


def test_score_returns_value_in_range(G: nx.DiGraph, stockout_paths: list) -> None:
    for path in stockout_paths:
        s = score_path(G, path)
        assert 0.0 <= s <= 1.0, f"Score {s} out of range for path {path}"


def test_breakdown_composite_matches_weighted_sum(G: nx.DiGraph, stockout_paths: list) -> None:
    weights = PathScoringWeights()
    for path in stockout_paths[:3]:
        bd = score_path_with_breakdown(G, path)
        expected = (
            weights.entity_match * bd.entity_match
            + weights.causal_confidence * bd.causal_confidence
            + weights.data_recency * bd.data_recency
            + weights.kpi_relevance * bd.kpi_relevance
            + weights.data_availability * bd.data_availability
            + weights.path_simplicity * bd.path_simplicity
        )
        # score_path and the breakdown sum should agree
        actual = score_path(G, path)
        assert abs(actual - expected) < 1e-4, f"score_path {actual} != weighted sum {expected}"


def test_weights_sum_to_one() -> None:
    w = PathScoringWeights()
    total = (
        w.entity_match + w.causal_confidence + w.data_recency
        + w.kpi_relevance + w.data_availability + w.path_simplicity
    )
    assert abs(total - 1.0) < 1e-6, f"Weights sum to {total}, expected 1.0"


def test_path_simplicity_decreases_with_length(G: nx.DiGraph, stockout_paths: list) -> None:
    if len(stockout_paths) < 2:
        pytest.skip("Need at least 2 paths")
    sorted_paths = sorted(stockout_paths, key=len)
    scores = [score_path_with_breakdown(G, p).path_simplicity for p in sorted_paths]
    for i in range(len(scores) - 1):
        assert scores[i] >= scores[i + 1] - 1e-9, (
            f"Simplicity not monotone: {scores[i]} < {scores[i + 1]}"
        )


def test_no_negative_signals(G: nx.DiGraph, stockout_paths: list) -> None:
    for path in stockout_paths:
        bd = score_path_with_breakdown(G, path)
        for field_name in (
            "entity_match", "causal_confidence", "data_recency",
            "kpi_relevance", "data_availability", "path_simplicity",
        ):
            val = getattr(bd, field_name)
            assert val >= 0.0, f"{field_name} is negative: {val}"
