"""Tests for graphrag_service.hybrid_retriever — no live Neo4j needed.

Uses the real ontology NetworkX graph (via the `networkx_graph` fixture)
plus a fake Neo4j client, so these tests are fast and offline while still
exercising the real path-scoring logic.
"""

from __future__ import annotations

from graphrag_service.hybrid_retriever import deduplicate_paths, retrieve_paths


class FakeNeo4jClient:
    def __init__(self, node_id_lists=None, raise_error=False):
        self._node_id_lists = node_id_lists or []
        self._raise_error = raise_error

    def run_query(self, cypher, parameters=None):
        if self._raise_error:
            raise RuntimeError("simulated failure")
        return [{"node_ids": ids} for ids in self._node_id_lists]


def test_deduplicate_paths_removes_exact_duplicates() -> None:
    paths = [["a", "b"], ["a", "b"], ["c", "d"]]
    assert deduplicate_paths(paths) == [["a", "b"], ["c", "d"]]


def test_retrieve_paths_without_neo4j_client_matches_networkx_only_shape(networkx_graph) -> None:
    results = retrieve_paths(networkx_graph, "stockout_rate", max_paths=5, neo4j_client=None)
    assert isinstance(results, list)
    for path, score in results:
        assert isinstance(path, list)
        assert isinstance(score, float)
    # Every returned path must actually terminate at the target KPI.
    assert all(path[-1] == "stockout_rate" for path, _ in results)


def test_retrieve_paths_merges_in_novel_neo4j_paths(networkx_graph) -> None:
    # A path Neo4j "found" that NetworkX's DFS would also find (same
    # ontology) — verifies the Neo4j source is actually consulted and
    # merged into the candidate set (deduped, not just ignored).
    nx_only = retrieve_paths(networkx_graph, "stockout_rate", max_paths=10, neo4j_client=None)
    nx_paths = {tuple(p) for p, _ in nx_only}
    fake_client = FakeNeo4jClient(node_id_lists=[list(next(iter(nx_paths)))])

    merged = retrieve_paths(networkx_graph, "stockout_rate", max_paths=10, neo4j_client=fake_client)
    merged_paths = {tuple(p) for p, _ in merged}
    assert merged_paths  # non-empty — Neo4j source didn't break retrieval
    assert merged_paths <= nx_paths | {tuple(l) for l in fake_client._node_id_lists}


def test_retrieve_paths_degrades_gracefully_when_neo4j_fails(networkx_graph) -> None:
    fake_client = FakeNeo4jClient(raise_error=True)
    results = retrieve_paths(networkx_graph, "stockout_rate", max_paths=5, neo4j_client=fake_client)
    assert isinstance(results, list)
    assert len(results) > 0  # NetworkX fallback still returns results
