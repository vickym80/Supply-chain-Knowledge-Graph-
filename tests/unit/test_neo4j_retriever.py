"""Tests for graphrag_service.neo4j_retriever using a fake Neo4jClient.

No live Neo4j connection required.
"""

from __future__ import annotations

from graphrag_service.neo4j_retriever import find_causal_paths_neo4j


class FakeClient:
    def __init__(self, rows=None, raise_error=False):
        self._rows = rows or []
        self._raise_error = raise_error
        self.last_query = None
        self.last_params = None

    def run_query(self, cypher, parameters=None):
        self.last_query = cypher
        self.last_params = parameters
        if self._raise_error:
            raise RuntimeError("simulated Neo4j failure")
        return self._rows


def test_find_causal_paths_neo4j_parses_node_ids() -> None:
    client = FakeClient(rows=[{"node_ids": ["a", "b", "c"]}, {"node_ids": ["x", "y"]}])
    paths = find_causal_paths_neo4j(client, "stockout_rate", max_depth=5, max_paths=5)
    assert paths == [["a", "b", "c"], ["x", "y"]]


def test_find_causal_paths_neo4j_ignores_short_or_empty_paths() -> None:
    client = FakeClient(rows=[{"node_ids": ["a"]}, {"node_ids": []}, {"node_ids": None}])
    paths = find_causal_paths_neo4j(client, "stockout_rate")
    assert paths == []


def test_find_causal_paths_neo4j_returns_empty_on_query_failure() -> None:
    client = FakeClient(raise_error=True)
    paths = find_causal_paths_neo4j(client, "stockout_rate")
    assert paths == []


def test_find_causal_paths_neo4j_uses_temporal_query_when_as_of_date_given() -> None:
    client = FakeClient(rows=[])
    find_causal_paths_neo4j(client, "stockout_rate", as_of_date="2026-06-15")
    assert "valid_from" in client.last_query
    assert client.last_params["as_of_date"] == "2026-06-15"


def test_find_causal_paths_neo4j_no_max_depth_param_leaked() -> None:
    """max_depth is baked into the query text, not passed as a bound param."""
    client = FakeClient(rows=[])
    find_causal_paths_neo4j(client, "stockout_rate", max_depth=3)
    assert "max_depth" not in client.last_params
    assert "*1..3]" in client.last_query
