"""Prometheus metrics for the GraphRAG service.

Exposes metrics on /metrics (mounted by the FastAPI app in production mode).

Metrics:
  graphrag_path_retrieval_latency_seconds   — histogram
  entity_resolution_confidence              — histogram
  causal_estimation_duration_seconds        — histogram
  llm_tokens_used_total                     — counter (by provider, model)
  cache_hit_ratio                           — gauge (feature cache)
  rca_run_total                             — counter (by status)
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

_prometheus_available = False
try:
    from prometheus_client import (  # type: ignore[import]
        Counter,
        Gauge,
        Histogram,
        CollectorRegistry,
        generate_latest,
        CONTENT_TYPE_LATEST,
    )
    _prometheus_available = True
except ImportError:
    pass


def _noop(*args: Any, **kwargs: Any) -> None:
    pass


class _NoopMetric:
    def labels(self, **kwargs: Any) -> "_NoopMetric":
        return self
    def observe(self, value: float) -> None: pass
    def inc(self, amount: float = 1.0) -> None: pass
    def set(self, value: float) -> None: pass


if _prometheus_available:
    PATH_RETRIEVAL_LATENCY = Histogram(
        "graphrag_path_retrieval_latency_seconds",
        "End-to-end latency for causal path retrieval",
        buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0],
    )
    ENTITY_RESOLUTION_CONFIDENCE = Histogram(
        "entity_resolution_confidence",
        "Confidence score from entity resolver",
        buckets=[0.1, 0.2, 0.4, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0],
    )
    CAUSAL_ESTIMATION_DURATION = Histogram(
        "causal_estimation_duration_seconds",
        "Time spent running causal estimator",
        labelnames=["method"],
        buckets=[0.1, 0.5, 1.0, 5.0, 10.0, 30.0],
    )
    LLM_TOKENS_USED = Counter(
        "llm_tokens_used_total",
        "Cumulative LLM tokens consumed",
        labelnames=["provider", "model", "direction"],
    )
    CACHE_HIT_RATIO = Gauge(
        "cache_hit_ratio",
        "Fraction of feature requests served from Redis cache",
        labelnames=["cache_type"],
    )
    RCA_RUN_TOTAL = Counter(
        "rca_run_total",
        "Total RCA pipeline executions",
        labelnames=["status"],
    )
    FEATURE_FETCH_FALLBACK_TOTAL = Counter(
        "feature_fetch_fallback_total",
        "Feature fetches served by synthetic fallback instead of a live data source",
        labelnames=["reason"],
    )
else:
    logger.debug("prometheus_client not installed — metrics disabled")
    PATH_RETRIEVAL_LATENCY = _NoopMetric()         # type: ignore[assignment]
    ENTITY_RESOLUTION_CONFIDENCE = _NoopMetric()   # type: ignore[assignment]
    CAUSAL_ESTIMATION_DURATION = _NoopMetric()     # type: ignore[assignment]
    LLM_TOKENS_USED = _NoopMetric()               # type: ignore[assignment]
    CACHE_HIT_RATIO = _NoopMetric()               # type: ignore[assignment]
    RCA_RUN_TOTAL = _NoopMetric()                 # type: ignore[assignment]
    FEATURE_FETCH_FALLBACK_TOTAL = _NoopMetric()  # type: ignore[assignment]


def metrics_response() -> tuple[bytes, str]:
    """Return (body, content_type) for a /metrics endpoint."""
    if not _prometheus_available:
        return b"# prometheus_client not installed\n", "text/plain"
    return generate_latest(), CONTENT_TYPE_LATEST
