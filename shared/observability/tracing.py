"""OpenTelemetry tracing configuration and span helpers.

Instruments key operations:
  - entity_resolution
  - path_retrieval
  - causal_estimation
  - llm_call

Usage:
    from observability.tracing import configure_tracing, traced

    configure_tracing(service_name="supply-chain-graphrag")

    @traced("entity_resolution")
    async def my_fn(...): ...

    with get_tracer().start_as_current_span("my_span") as span:
        span.set_attribute("kpi", kpi_id)
"""

from __future__ import annotations

import functools
import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)

_TRACER: Any = None


def configure_tracing(
    service_name: str = "supply-chain-graphrag",
    otlp_endpoint: str | None = None,
) -> None:
    """Set up OpenTelemetry with OTLP or console exporter."""
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)

        if otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
        else:
            from opentelemetry.sdk.trace.export import ConsoleSpanExporter
            exporter = ConsoleSpanExporter()

        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        global _TRACER
        _TRACER = trace.get_tracer(service_name)
        logger.info("OpenTelemetry tracing configured (endpoint=%s)", otlp_endpoint or "console")

    except ImportError:
        logger.info("opentelemetry-sdk not installed — tracing disabled")


def get_tracer() -> Any:
    return _TRACER


def traced(span_name: str) -> Callable:
    """Decorator that wraps a sync or async function in an OTel span."""
    def decorator(fn: Callable) -> Callable:
        import asyncio

        @functools.wraps(fn)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            if _TRACER is None:
                return await fn(*args, **kwargs)
            with _TRACER.start_as_current_span(span_name):
                return await fn(*args, **kwargs)

        @functools.wraps(fn)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            if _TRACER is None:
                return fn(*args, **kwargs)
            with _TRACER.start_as_current_span(span_name):
                return fn(*args, **kwargs)

        return async_wrapper if asyncio.iscoroutinefunction(fn) else sync_wrapper

    return decorator
