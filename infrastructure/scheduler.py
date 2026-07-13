"""In-process job scheduler for the two recurring "live data" jobs:
incremental instance-data sync (``graph_loader.incremental_sync``) and batch
ATE re-estimation (``rca_agent.batch_reestimation``).

Why APScheduler running inside the FastAPI process, rather than
Airflow/Celery/a Kubernetes CronJob: the current deployment surface is a
single ``uvicorn`` container (see ``docker-compose.yml``) with no
broker/orchestrator anywhere in the stack. Starting/stopping an in-process
scheduler in ``lifespan()`` — the same pattern already used for the Neo4j
client, the ontology graph cache, and the embedding store — needs zero new
infrastructure. Revisit this choice if the API is ever scaled to multiple
replicas or the job graph grows beyond these two independent ticks.

Multi-replica safety: if the API *is* ever scaled out, every replica would
otherwise run each job on every tick. Each job body is wrapped in a
short-lived Redis lock (``SET key val NX EX ttl``) so only one replica's
job actually executes per tick — a ~10-line mitigation, not a new subsystem.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

_scheduler: Optional[Any] = None

_SYNC_LOCK_KEY = "sync"
_REESTIMATION_LOCK_KEY = "batch_reestimation"


def _with_redis_lock(redis_client: Any, name: str, ttl_seconds: int, fn: Callable[[], None]) -> None:
    lock_key = f"scheduler:lock:{name}"
    acquired = redis_client.set(lock_key, "1", nx=True, ex=ttl_seconds)
    if not acquired:
        logger.debug("Scheduler job %s skipped — another replica holds the lock", name)
        return
    try:
        fn()
    except Exception:  # noqa: BLE001
        logger.exception("Scheduler job %s failed", name)
    finally:
        redis_client.delete(lock_key)


def _run_incremental_sync(get_neo4j_client: Callable[[], Any]) -> None:
    from config.settings import get_settings
    from graph_loader.incremental_sync import run_sync
    from infrastructure.redis_client import get_redis_client

    settings = get_settings()
    client = get_neo4j_client()
    if client is None:
        logger.warning("Incremental sync tick skipped — Neo4j client unavailable")
        return
    redis_client = get_redis_client(settings.redis_url)

    def _job() -> None:
        result = run_sync(client, redis_client, settings.ontology_version)
        logger.info("Incremental sync tick: %s", result)
        if result.get("status") == "synced":
            # Make the new data visible to RCA queries immediately, rather
            # than waiting for the next scheduled graph refresh.
            from graphrag_service.graph_cache import get_graph_cache
            get_graph_cache().refresh(client)

    _with_redis_lock(redis_client, _SYNC_LOCK_KEY, ttl_seconds=settings.graph_sync_interval_minutes * 60, fn=_job)


def _run_batch_reestimation(get_neo4j_client: Callable[[], Any]) -> None:
    from config.settings import get_settings
    from infrastructure.redis_client import get_redis_client

    settings = get_settings()
    client = get_neo4j_client()
    if client is None:
        logger.warning("Batch re-estimation tick skipped — Neo4j client unavailable")
        return
    redis_client = get_redis_client(settings.redis_url)

    def _job() -> None:
        # Deferred import: batch_reestimation depends on the full causal
        # stack (dowhy/econml) and is only needed on this weekly tick.
        from rca_agent.batch_reestimation import run_batch_reestimation
        result = run_batch_reestimation(client)
        logger.info("Batch ATE re-estimation tick: %s", result)

    # Long TTL — this job can run for a while (many edges, real causal fits).
    _with_redis_lock(redis_client, _REESTIMATION_LOCK_KEY, ttl_seconds=60 * 60 * 2, fn=_job)


def start_scheduler(get_neo4j_client: Callable[[], Any]) -> Optional[Any]:
    """Start the scheduler and register both jobs. No-op if disabled or if
    APScheduler isn't installed. Returns the scheduler instance (or None)."""
    global _scheduler

    from config.settings import get_settings
    settings = get_settings()
    if not settings.scheduler_enabled:
        logger.info("Scheduler disabled via settings.scheduler_enabled=False")
        return None

    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError:
        logger.warning("apscheduler not installed — scheduled jobs (incremental sync, "
                        "batch re-estimation) will not run")
        return None

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        _run_incremental_sync,
        trigger="interval",
        minutes=settings.graph_sync_interval_minutes,
        args=[get_neo4j_client],
        id="incremental_sync",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _run_batch_reestimation,
        trigger=CronTrigger.from_crontab(settings.ate_reestimation_cron),
        args=[get_neo4j_client],
        id="batch_reestimation",
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info(
        "Scheduler started: incremental_sync every %d min, batch_reestimation on '%s'",
        settings.graph_sync_interval_minutes, settings.ate_reestimation_cron,
    )
    return scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
