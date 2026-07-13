"""Ontology node embedding store backed by ChromaDB.

Embeds all ontology node names + descriptions using sentence-transformers
and stores them in a ChromaDB collection for fast semantic similarity search.

The collection is populated once at startup and refreshed when the ontology
version changes.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

_EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # fast, good quality for entity matching
_COLLECTION_NAME = "ontology_nodes"


class EmbeddingStore:
    """Wrapper around a ChromaDB collection of ontology node embeddings."""

    def __init__(
        self,
        ontology_dir: Path,
        chroma_host: str = "localhost",
        chroma_port: int = 8000,
        use_local: bool = True,
    ) -> None:
        self._ontology_dir = ontology_dir
        self._collection = self._init_collection(chroma_host, chroma_port, use_local)
        self._populate_if_empty()

    def _init_collection(self, host: str, port: int, use_local: bool):  # type: ignore[return]
        try:
            import chromadb  # type: ignore[import]
        except ImportError as exc:
            raise ImportError("Install chromadb: pip install chromadb") from exc

        if use_local:
            client = chromadb.Client()  # in-memory for tests / dev
        else:
            client = chromadb.HttpClient(host=host, port=port)

        return client.get_or_create_collection(
            name=_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    def _load_nodes(self) -> list[dict]:
        nodes = []
        for yaml_file in ["nodes.yaml", "risk_taxonomy.yaml", "logistics_network.yaml"]:
            path = self._ontology_dir / yaml_file
            if path.exists():
                data = yaml.safe_load(path.read_text()) or []
                nodes.extend(data)
        return nodes

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import]
        except ImportError as exc:
            raise ImportError("Install sentence-transformers: pip install sentence-transformers") from exc

        model = SentenceTransformer(_EMBEDDING_MODEL)
        return model.encode(texts, convert_to_numpy=True).tolist()

    def _populate_if_empty(self) -> None:
        if self._collection.count() > 0:
            logger.info("Embedding store already populated (%d nodes)", self._collection.count())
            return
        self.rebuild()

    def rebuild(self) -> None:
        """Re-embed all ontology nodes and replace the collection contents."""
        nodes = self._load_nodes()
        if not nodes:
            logger.warning("No ontology nodes found to embed")
            return

        ids, documents, metadatas = [], [], []
        for node in nodes:
            node_id = node.get("id")
            name = node.get("name", node_id)
            description = node.get("description", "")
            label = node.get("label", "OntologyNode")
            if not node_id:
                continue
            text = f"{name}. {description}"
            ids.append(node_id)
            documents.append(text)
            metadatas.append({"id": node_id, "name": name, "label": label})

        embeddings = self._embed_texts(documents)

        # Replace all existing entries
        existing_ids = self._collection.get(include=[])["ids"]
        if existing_ids:
            self._collection.delete(ids=existing_ids)

        self._collection.add(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)
        logger.info("Embedding store rebuilt with %d ontology nodes", len(ids))

    def search(
        self,
        query: str,
        n_results: int = 10,
        label_filter: Optional[str] = None,
    ) -> list[dict]:
        """Search for nodes similar to query text.

        Returns a list of dicts with id, name, label, similarity_score.
        """
        where = {"label": {"$eq": label_filter}} if label_filter else None
        results = self._collection.query(
            query_texts=[query],
            n_results=min(n_results, max(1, self._collection.count())),
            where=where,
            include=["metadatas", "distances"],
        )
        candidates = []
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]
        for meta, dist in zip(metas, dists):
            candidates.append({
                **meta,
                "similarity_score": round(1.0 - float(dist), 4),
            })
        return sorted(candidates, key=lambda x: x["similarity_score"], reverse=True)
