"""Causal path retrieval.

This module provides functions to traverse the knowledge graph and find
candidate causal paths leading to a target KPI.  Paths are represented as
lists of node identifiers ordered from cause to effect.  Only edges of
the types in VALID_CAUSAL_EDGE_TYPES are considered.

Fix H2: DFS now only adds a path when it reaches a true root node (no valid
upstream predecessors in this path context) or the depth ceiling.  Previously
every node visited was immediately pushed as a partial path, which filled
max_paths with redundant sub-chains and displaced the actual root-cause paths.

Fix L1: AMPLIFIES is now included alongside CAUSES / CONTRIBUTES_TO / MEDIATES
so that risk-amplification edges (e.g., geopolitical_risk AMPLIFIES
port_congestion) are traversable during upstream search.
"""

from __future__ import annotations

from typing import List

import networkx as nx


VALID_CAUSAL_EDGE_TYPES = {"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}


def find_causal_paths(
    G: nx.DiGraph,
    target_kpi: str,
    max_depth: int = 5,
    max_paths: int = 5,
) -> List[List[str]]:
    """Find causal paths ending at the target KPI.

    Traverses the graph in reverse (from effect to cause) following edges
    whose ``type`` is in ``VALID_CAUSAL_EDGE_TYPES``.  A path is emitted
    only when the traversal reaches a genuine root node (no valid upstream
    predecessors within the current path) or the depth ceiling.  This prevents
    redundant sub-paths of longer chains from consuming the result slots.

    Args:
        G: Directed graph containing the ontology.
        target_kpi: Node identifier of the KPI.
        max_depth: Maximum number of causal hops upstream.
        max_paths: Maximum number of paths to return.

    Returns:
        A list of complete paths ordered from root cause to KPI, sorted by
        descending depth (longest / most specific root cause first) then by
        causal confidence.
    """
    if target_kpi not in G:
        return []

    paths: List[List[str]] = []
    visited_tuples: set = set()

    def _valid_preds(node: str, path_set: frozenset) -> List[str]:
        """Return predecessors reachable via a valid causal edge type,
        excluding nodes already in the current path (cycle guard)."""
        result = []
        for pred in G.predecessors(node):
            if pred in path_set:
                continue
            ed = G.get_edge_data(pred, node) or {}
            if ed.get("type") in VALID_CAUSAL_EDGE_TYPES:
                result.append(pred)
        return result

    def dfs(current: str, path: List[str], depth: int, path_set: frozenset) -> None:
        if len(paths) >= max_paths:
            return

        preds = _valid_preds(current, path_set)
        is_terminal = (not preds) or (depth >= max_depth)

        if is_terminal:
            # Only record paths that include at least one cause node above the KPI
            if len(path) >= 2:
                pt = tuple(path)
                if pt not in visited_tuples:
                    visited_tuples.add(pt)
                    paths.append(path[:])
            return

        for pred in preds:
            if len(paths) >= max_paths:
                return
            new_path = [pred] + path
            dfs(pred, new_path, depth + 1, path_set | {pred})

    dfs(target_kpi, [target_kpi], 0, frozenset({target_kpi}))

    # Sort: longer (more specific root) paths first; break ties by first-edge confidence
    def _sort_key(p: List[str]) -> tuple:
        first_edge_conf = (G.get_edge_data(p[0], p[1]) or {}).get("confidence", 0.0) if len(p) > 1 else 0.0
        return (-len(p), -first_edge_conf)

    paths.sort(key=_sort_key)
    return paths[:max_paths]
