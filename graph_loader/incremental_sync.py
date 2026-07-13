"""Incremental instance-data sync — the write-side half of "live graph refresh".

Historically, new supply-chain data only reached Neo4j via a manual, one-shot
CLI run of ``graph_loader.load_all``. This module lets new KPI/inventory
observations land continuously instead: it tracks a watermark (the last date
successfully synced, in Redis) and, on each tick, pulls every day's worth of
new records since then and upserts them via the same idempotent MERGE
builders the one-shot loader uses (``load_node_records``/``load_edge_records``
in ``neo4j_loader.py`` — no new Cypher).

Data source: in this environment (no live Databricks credentials configured
— see ``rca_agent/databricks_client.py``), new rows come from the simulated
live feed in ``graph_loader/mock_live_feed.py``. When the client's real
Databricks credentials are wired in, replace ``_pull_new_records`` with a
query against the relevant gold tables for rows newer than the watermark —
everything downstream (upsert, watermark tracking, cache refresh) is already
source-agnostic.

Deliberately out of scope: ontology *structure* (new node/edge types). This
only syncs instance-level facts. Adding or removing causal relationships
stays a human-reviewed ``nodes.yaml``/``edges.yaml`` change, loaded via
``graph_loader.load_all`` — auto-syncing graph structure from a pipeline
would remove human review from the thing whose entire value is auditable
causal reasoning.
"""

from __future__ import annotations

import datetime
import logging
import sys
from typing import Any, Optional

from . import mock_live_feed
from .neo4j_client import Neo4jClient
from .neo4j_loader import load_edge_records, load_node_records

logger = logging.getLogger(__name__)

_WATERMARK_KEY = "sync:watermark:instance_data"
_SOURCE_LABEL = "incremental_sync"
_MAX_BACKFILL_DAYS = 14  # cap catch-up if the job hasn't run in a while


def _get_watermark(redis_client: Any) -> Optional[datetime.date]:
    raw = redis_client.get(_WATERMARK_KEY)
    if not raw:
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def _set_watermark(redis_client: Any, day: datetime.date) -> None:
    # No TTL — this is a durable pointer, not a cache entry.
    redis_client.setex(_WATERMARK_KEY, 60 * 60 * 24 * 365, day.isoformat())


def _pull_new_records(since: datetime.date, until: datetime.date) -> tuple[list[dict], list[dict]]:
    """Return (nodes, edges) for every day in (since, until] — exclusive of
    the watermark day itself (already synced), inclusive of today."""
    nodes: list[dict] = []
    edges: list[dict] = []
    day = since + datetime.timedelta(days=1)
    while day <= until:
        day_nodes, day_edges = mock_live_feed.generate_tick(day)
        nodes.extend(day_nodes)
        edges.extend(day_edges)
        day += datetime.timedelta(days=1)
    return nodes, edges


def run_sync(
    client: Neo4jClient,
    redis_client: Any,
    ontology_version: str = "2.0.0",
    as_of: Optional[datetime.date] = None,
) -> dict[str, Any]:
    """Run one incremental sync tick. Safe to call repeatedly (idempotent)."""
    today = as_of or datetime.date.today()
    watermark = _get_watermark(redis_client)
    since = watermark or (today - datetime.timedelta(days=1))
    if (today - since).days > _MAX_BACKFILL_DAYS:
        logger.warning(
            "Watermark %s is more than %d days old — capping backfill to avoid a huge batch",
            since, _MAX_BACKFILL_DAYS,
        )
        since = today - datetime.timedelta(days=_MAX_BACKFILL_DAYS)

    if since >= today:
        return {"status": "no_op", "reason": "already up to date", "watermark": today.isoformat()}

    nodes, edges = _pull_new_records(since, today)
    node_count = load_node_records(client, nodes, ontology_version, _SOURCE_LABEL)
    edge_count, skipped = load_edge_records(client, edges, ontology_version, _SOURCE_LABEL)
    _set_watermark(redis_client, today)

    logger.info(
        "Incremental sync: %d new nodes, %d new edges (%d skipped) since %s through %s",
        node_count, edge_count, skipped, since, today,
    )
    return {
        "status": "synced",
        "since": since.isoformat(),
        "through": today.isoformat(),
        "node_count": node_count,
        "edge_count": edge_count,
        "skipped_edge_count": skipped,
    }


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    from config.settings import get_settings
    from infrastructure.redis_client import get_redis_client

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run a single sync tick and exit")
    args = parser.parse_args(argv)
    if not args.once:
        parser.error("only --once is currently supported (scheduled ticks run via infrastructure.scheduler)")

    settings = get_settings()
    client = Neo4jClient(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password.get_secret_value(),
        database=settings.neo4j_database,
        max_pool_size=settings.neo4j_max_pool_size,
    )
    try:
        if not client.health_check():
            print("ERROR: Neo4j health check failed", file=sys.stderr)
            return 1
        redis_client = get_redis_client(settings.redis_url)
        result = run_sync(client, redis_client, settings.ontology_version)
        print(result)
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
