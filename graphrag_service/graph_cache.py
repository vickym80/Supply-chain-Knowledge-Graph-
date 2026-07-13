"""In-memory ontology graph cache with an explicit refresh path.

Replaces the bare ``@lru_cache(maxsize=1)`` that used to sit on
``main.py::_get_graph()``: that cache was built once at startup and never
invalidated, so new data written to Neo4j (via ``graph_loader.load_all`` or
the incremental sync job) was invisible to a running API process until it
was restarted.

This holds a single ``(graph, built_at)`` pair behind a lock and exposes:
  - ``get()``  — today's behavior: build on first call, then return the
    cached graph.
  - ``refresh()`` — rebuild from Neo4j and atomically swap the reference.
    In-flight requests holding the old graph object are unaffected — a
    ``networkx.DiGraph`` is not safe to mutate under concurrent readers, so
    this replaces the reference rather than mutating in place.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Optional

import networkx as nx

logger = logging.getLogger(__name__)


class GraphCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._graph: Optional[nx.DiGraph] = None
        self._built_at: Optional[datetime] = None

    def get(self, client) -> nx.DiGraph:  # noqa: ANN001 - Neo4jClient, avoid import cycle
        """Return the cached graph, building it on first call."""
        graph = self._graph
        if graph is not None:
            return graph
        with self._lock:
            if self._graph is None:
                self._build(client)
            return self._graph  # type: ignore[return-value]

    def refresh(self, client) -> nx.DiGraph:  # noqa: ANN001
        """Rebuild from Neo4j and atomically swap in the new graph."""
        with self._lock:
            self._build(client)
            return self._graph  # type: ignore[return-value]

    def _build(self, client) -> None:  # noqa: ANN001
        from .neo4j_retriever import fetch_ontology_graph
        new_graph = fetch_ontology_graph(client)
        self._graph = new_graph
        self._built_at = datetime.now(timezone.utc)
        logger.info(
            "Ontology graph (re)built: %d nodes, %d edges",
            new_graph.number_of_nodes(), new_graph.number_of_edges(),
        )

    @property
    def built_at(self) -> Optional[datetime]:
        return self._built_at


_cache = GraphCache()


def get_graph_cache() -> GraphCache:
    return _cache
