"""Structured JSON logging via structlog with correlation ID propagation.

Call ``configure_logging()`` once at application startup (in the FastAPI
lifespan handler).  After that, every ``structlog.get_logger()`` call returns
a bound logger that emits JSON with:
  - timestamp (ISO 8601, UTC)
  - log_level
  - correlation_id (thread-local or asyncio context var)
  - service (set at configure time)
  - all extra fields passed to the log call
"""

from __future__ import annotations

import logging
import sys
from typing import Any


def configure_logging(
    level: str = "INFO",
    service: str = "supply-chain-graphrag",
    json_output: bool = True,
) -> None:
    """Configure structlog (preferred) or stdlib logging as fallback."""
    try:
        import structlog

        shared_processors: list[Any] = [
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            # NOT structlog.stdlib.add_logger_name: that processor does
            # `event_dict["logger"] = logger.name`, which assumes a stdlib
            # `logging.Logger` — but PrintLoggerFactory below produces a bare
            # `structlog.PrintLogger` with no `.name` attribute, so it raises
            # AttributeError on every log call. `service` (bound below) and
            # each event's own fields already identify the source.
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
        ]

        if json_output:
            shared_processors.append(structlog.processors.JSONRenderer())
        else:
            shared_processors.append(structlog.dev.ConsoleRenderer())

        structlog.configure(
            processors=shared_processors,
            wrapper_class=structlog.make_filtering_bound_logger(
                getattr(logging, level.upper(), logging.INFO)
            ),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(sys.stdout),
            cache_logger_on_first_use=True,
        )

        # Bind service name globally
        structlog.contextvars.bind_contextvars(service=service)

    except ImportError:
        # Graceful fallback: stdlib logging
        logging.basicConfig(
            stream=sys.stdout,
            level=getattr(logging, level.upper(), logging.INFO),
            format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
        )


def bind_correlation_id(correlation_id: str) -> None:
    """Bind correlation ID to the current async context."""
    try:
        import structlog
        structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
    except ImportError:
        pass


def clear_correlation_id() -> None:
    try:
        import structlog
        structlog.contextvars.clear_contextvars()
    except ImportError:
        pass
