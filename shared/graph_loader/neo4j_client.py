"""Production Neo4j client with connection pooling and parameterized queries.

Uses the official neo4j Python driver. All queries are parameterized to
prevent Cypher injection. Schema constraints are created idempotently on
startup.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class Neo4jClient:
    """Thread-safe Neo4j client backed by a connection pool.

    Usage::

        client = Neo4jClient(uri, user, password)
        records = client.run_query("MATCH (n:KPI) RETURN n.id AS id", {})
        client.close()
    """

    def __init__(
        self,
        uri: str,
        user: str,
        password: str,
        database: str = "neo4j",
        max_pool_size: int = 50,
    ) -> None:
        try:
            from neo4j import GraphDatabase  # type: ignore[import]
        except ImportError as exc:
            raise ImportError("Install the neo4j driver: pip install neo4j") from exc

        self._driver = GraphDatabase.driver(
            uri,
            auth=(user, password),
            max_connection_pool_size=max_pool_size,
        )
        self._database = database
        logger.info("Neo4j client connected to %s (db=%s)", uri, database)

    # ── Public interface ──────────────────────────────────────────────────

    def run_query(
        self,
        cypher: str,
        parameters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a read query and return a list of record dicts."""
        params = parameters or {}
        with self._driver.session(database=self._database) as session:
            result = session.run(cypher, params)
            return [dict(record) for record in result]

    def run_write(
        self,
        cypher: str,
        parameters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a write query inside a transaction with automatic retry."""
        params = parameters or {}

        def _tx(tx: Any) -> list[dict[str, Any]]:
            result = tx.run(cypher, params)
            return [dict(record) for record in result]

        with self._driver.session(database=self._database) as session:
            return session.execute_write(_tx)

    def run_write_batch(self, statements: list[tuple[str, dict[str, Any]]]) -> None:
        """Execute multiple write statements in a single transaction."""

        def _tx(tx: Any) -> None:
            for cypher, params in statements:
                tx.run(cypher, params)

        with self._driver.session(database=self._database) as session:
            session.execute_write(_tx)

    def create_schema_constraints(self) -> None:
        """Create uniqueness constraints and full-text indexes (idempotent)."""
        ddl: list[tuple[str, dict[str, Any]]] = [
            (
                "CREATE CONSTRAINT node_id_unique IF NOT EXISTS "
                "FOR (n:OntologyNode) REQUIRE n.id IS UNIQUE",
                {},
            ),
            (
                "CREATE INDEX kpi_id_idx IF NOT EXISTS "
                "FOR (k:KPI) ON (k.id)",
                {},
            ),
            (
                "CREATE INDEX driver_id_idx IF NOT EXISTS "
                "FOR (d:CausalDriver) ON (d.id)",
                {},
            ),
            (
                "CREATE INDEX supplier_id_idx IF NOT EXISTS "
                "FOR (s:Supplier) ON (s.id)",
                {},
            ),
            (
                "CREATE INDEX sku_id_idx IF NOT EXISTS "
                "FOR (s:SKU) ON (s.id)",
                {},
            ),
        ]
        for cypher, params in ddl:
            try:
                self.run_write(cypher, params)
            except Exception as exc:  # noqa: BLE001
                logger.warning("DDL statement skipped (may already exist): %s — %s", cypher[:60], exc)

        # Full-text index requires separate syntax
        fts = (
            "CREATE FULLTEXT INDEX entity_name_fts IF NOT EXISTS "
            "FOR (n:OntologyNode) ON EACH [n.name, n.description]"
        )
        try:
            self.run_write(fts, {})
        except Exception as exc:  # noqa: BLE001
            logger.warning("Full-text index creation skipped: %s", exc)

        logger.info("Neo4j schema constraints and indexes created")

    def health_check(self) -> bool:
        """Return True if the database responds to a trivial query."""
        try:
            self.run_query("RETURN 1 AS alive", {})
            return True
        except Exception:  # noqa: BLE001
            return False

    def close(self) -> None:
        """Release the connection pool."""
        self._driver.close()
        logger.info("Neo4j client closed")

    # ── Context manager support ───────────────────────────────────────────

    def __enter__(self) -> "Neo4jClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
