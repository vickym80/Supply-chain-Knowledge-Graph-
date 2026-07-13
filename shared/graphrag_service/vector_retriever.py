"""Vector-similarity path retrieval from ChromaDB.

Stores previously retrieved and scored causal paths as embeddings so that
similar future queries can benefit from historical results without re-running
full graph traversal.  Acts as a semantic cache for causal paths.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_PATH_COLLECTION = "causal_paths"
_EMBEDDING_MODEL = "all-MiniLM-L6-v2"


class VectorPathRetriever:
    """ChromaDB-backed store of embedded causal paths."""

    def __init__(self, use_local: bool = True, host: str = "localhost", port: int = 8000) -> None:
        self._collection = self._init_collection(use_local, host, port)

    def _init_collection(self, use_local: bool, host: str, port: int):  # type: ignore[return]
        try:
            import chromadb  # type: ignore[import]
        except ImportError:
            logger.warning("chromadb not installed; vector path retrieval disabled")
            return None

        client = chromadb.Client() if use_local else chromadb.HttpClient(host=host, port=port)
        return client.get_or_create_collection(
            name=_PATH_COLLECTION,
            metadata={"hnsw:space": "cosine"},
        )

    def _embed(self, text: str) -> list[float]:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import]
            model = SentenceTransformer(_EMBEDDING_MODEL)
            return model.encode([text], convert_to_numpy=True)[0].tolist()
        except ImportError:
            return []

    def store_path(self, query: str, path: list[str], score: float, target_kpi: str) -> None:
        """Store a causal path embedding keyed by the query that produced it."""
        if not self._collection:
            return
        path_sig = " → ".join(path)
        doc_id = f"{target_kpi}::{path_sig}"[:200]
        embedding = self._embed(f"{query} {path_sig}")
        if not embedding:
            return
        try:
            self._collection.upsert(
                ids=[doc_id],
                documents=[path_sig],
                embeddings=[embedding],
                metadatas=[{"path_json": json.dumps(path), "score": score, "kpi": target_kpi}],
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Failed to store path embedding: %s", exc)

    def search(
        self,
        query: str,
        target_kpi: str,
        top_k: int = 10,
        min_score: float = 0.65,
    ) -> list[list[str]]:
        """Retrieve similar causal paths for a query."""
        if not self._collection or self._collection.count() == 0:
            return []
        embedding = self._embed(query)
        if not embedding:
            return []
        try:
            results = self._collection.query(
                query_embeddings=[embedding],
                n_results=min(top_k, self._collection.count()),
                where={"kpi": {"$eq": target_kpi}},
                include=["metadatas", "distances"],
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Vector path search failed: %s", exc)
            return []

        paths = []
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]
        for meta, dist in zip(metas, dists):
            similarity = 1.0 - float(dist)
            if similarity >= min_score:
                try:
                    paths.append(json.loads(meta["path_json"]))
                except (KeyError, json.JSONDecodeError):
                    pass
        return paths
