"""Databricks SQL client using the official databricks-sql-connector.

All queries are fully parameterized — no f-string SQL construction here.
Caller provides named parameters which are bound by the connector.

Falls back gracefully if the connector is not installed (import guard).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

_CONNECTOR_AVAILABLE = False
try:
    from databricks import sql as _dbsql  # type: ignore[import]
    _CONNECTOR_AVAILABLE = True
except ImportError:
    pass


class DatabricksSQLClient:
    """Thin wrapper over databricks-sql-connector with a connection pool."""

    def __init__(
        self,
        server_hostname: str,
        http_path: str,
        access_token: str,
        catalog: str = "supply_chain",
        schema: str = "gold",
    ) -> None:
        if not _CONNECTOR_AVAILABLE:
            raise RuntimeError(
                "databricks-sql-connector not installed: pip install databricks-sql-connector"
            )
        self._server_hostname = server_hostname
        self._http_path = http_path
        self._access_token = access_token
        self._catalog = catalog
        self._schema = schema
        self._conn: Any = None

    def _get_connection(self) -> Any:
        if self._conn is None:
            self._conn = _dbsql.connect(
                server_hostname=self._server_hostname,
                http_path=self._http_path,
                access_token=self._access_token,
                catalog=self._catalog,
                schema=self._schema,
            )
        return self._conn

    def execute(
        self,
        query: str,
        parameters: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, Any]]:
        """Execute a parameterized read query and return rows as dicts."""
        conn = self._get_connection()
        with conn.cursor() as cursor:
            cursor.execute(query, parameters or {})
            cols = [desc[0] for desc in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @classmethod
    def from_settings(cls) -> "DatabricksSQLClient":
        """Build a client from application settings."""
        from config.settings import get_settings
        s = get_settings()
        if not s.databricks_host or not s.databricks_http_path or not s.databricks_token:
            raise ValueError(
                "Databricks connection requires DATABRICKS_HOST, "
                "DATABRICKS_HTTP_PATH, DATABRICKS_TOKEN environment variables."
            )
        return cls(
            server_hostname=s.databricks_host,
            http_path=s.databricks_http_path,
            access_token=s.databricks_token.get_secret_value(),
            catalog=s.databricks_catalog,
            schema=s.databricks_schema,
        )
