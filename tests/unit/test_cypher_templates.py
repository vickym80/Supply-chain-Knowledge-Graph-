"""Tests for graphrag_service.cypher_templates — no live Neo4j needed.

Locks in the fix for the illegal `*1..$max_depth` variable-length
relationship parameterization (Cypher only allows literal integers in
that position) and consistent AMPLIFIES/MEDIATES coverage across the
multi-hop causal query builders.
"""

from graphrag_service.cypher_templates import (
    CAUSAL_EDGE_TYPES,
    MAX_DEPTH,
    MIN_DEPTH,
    build_causal_path_query,
    build_full_causal_path_query,
    build_kpi_drivers_query,
    build_temporal_validity_query,
)


def test_causal_edge_types_includes_amplifies_and_mediates() -> None:
    assert "AMPLIFIES" in CAUSAL_EDGE_TYPES
    assert "MEDIATES" in CAUSAL_EDGE_TYPES


def test_build_causal_path_query_interpolates_literal_depth() -> None:
    query = build_causal_path_query(max_depth=3)
    assert "*1..3]" in query
    assert "$max_depth" not in query  # illegal inside a variable-length bound


def test_build_causal_path_query_clamps_depth_to_max() -> None:
    query = build_causal_path_query(max_depth=999)
    assert f"*1..{MAX_DEPTH}]" in query


def test_build_causal_path_query_clamps_depth_to_min() -> None:
    query = build_causal_path_query(max_depth=0)
    assert f"*1..{MIN_DEPTH}]" in query


def test_build_full_causal_path_query_uses_same_edge_types() -> None:
    query = build_full_causal_path_query(max_depth=4)
    assert "*1..4]" in query
    assert "AMPLIFIES" in query


def test_build_kpi_drivers_query_uses_same_edge_types() -> None:
    query = build_kpi_drivers_query(max_depth=5)
    assert "*1..5]" in query
    assert "AMPLIFIES" in query


def test_build_temporal_validity_query_includes_mediates_and_uses_limit_param() -> None:
    query = build_temporal_validity_query(max_depth=5)
    assert "MEDIATES" in query
    assert "$limit" in query
    assert "LIMIT 10" not in query  # old hardcoded limit, now parameterized
    assert "$max_depth" not in query
