"""Hybrid causal path retriever.

Merges results from three sources:
  1. NetworkX DFS over the in-memory graph `_get_graph()` builds from
     live Neo4j at startup — not an independent YAML fallback, just a
     fast in-process traversal of a Neo4j-sourced snapshot.
  2. Neo4j Cypher traversal (a fresh, live query — catches data that
     changed in Neo4j since the in-memory snapshot was built)
  3. Vector similarity cache (warm cache of prior retrievals)

Deduplicates by path signature, scores all candidates with the 6-signal
scorer, and returns the top-k ranked paths.
"""

from __future__ import annotations

import logging
from typing import Optional

import networkx as nx

from .path_retriever import find_causal_paths
from .path_scorer import score_path, PathScoringWeights, DEFAULT_WEIGHTS

logger = logging.getLogger(__name__)


def _path_signature(path: list[str]) -> tuple[str, ...]:
    return tuple(path)


def deduplicate_paths(paths: list[list[str]]) -> list[list[str]]:
    seen: set[tuple[str, ...]] = set()
    unique = []
    for p in paths:
        sig = _path_signature(p)
        if sig not in seen:
            seen.add(sig)
            unique.append(p)
    return unique


def retrieve_paths(
    G: nx.DiGraph,
    target_kpi: str,
    business_context: Optional[dict[str, str]] = None,
    time_window: Optional[str] = None,
    max_paths: int = 5,
    max_depth: int = 5,
    neo4j_client=None,
    vector_retriever=None,
    weights: PathScoringWeights = DEFAULT_WEIGHTS,
) -> list[tuple[list[str], float]]:
    """Retrieve and rank causal paths using all available backends.

    Returns:
        List of (path, score) tuples ordered by score descending.
    """
    ctx = business_context or {}
    all_paths: list[list[str]] = []

    # Source 1: NetworkX DFS over the Neo4j-sourced in-memory graph
    nx_paths = find_causal_paths(G, target_kpi, max_depth=max_depth, max_paths=max_paths * 2)
    all_paths.extend(nx_paths)
    logger.debug("NetworkX returned %d paths", len(nx_paths))

    # Source 2: Neo4j Cypher (when client is available)
    if neo4j_client is not None:
        try:
            from .neo4j_retriever import find_causal_paths_neo4j
            neo4j_paths = find_causal_paths_neo4j(
                neo4j_client, target_kpi, max_depth=max_depth, max_paths=max_paths * 2
            )
            all_paths.extend(neo4j_paths)
            logger.debug("Neo4j returned %d paths", len(neo4j_paths))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Neo4j retrieval failed: %s", exc)

    # Source 3: Vector cache (warm cache of prior successful retrievals)
    if vector_retriever is not None:
        try:
            cached_paths = vector_retriever.search(
                query=str(ctx),
                target_kpi=target_kpi,
                top_k=max_paths,
            )
            all_paths.extend(cached_paths)
            logger.debug("Vector cache returned %d paths", len(cached_paths))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Vector cache search failed: %s", exc)

    # Deduplicate
    unique_paths = deduplicate_paths(all_paths)

    # Score all candidates
    scored = [
        (path, score_path(
            G, path,
            business_context=ctx,
            target_kpi=target_kpi,
            time_window=time_window,
            weights=weights,
        ))
        for path in unique_paths
    ]

    # Sort by score descending
    scored.sort(key=lambda x: x[1], reverse=True)
    top = scored[:max_paths]

    # Store top results in vector cache for future queries
    if vector_retriever is not None:
        query_key = f"{target_kpi} {ctx.get('sku_id', '')} {ctx.get('dc_id', '')} {time_window or ''}"
        for path, sc in top:
            try:
                vector_retriever.store_path(query_key, path, sc, target_kpi)
            except Exception:  # noqa: BLE001
                pass

    return top
