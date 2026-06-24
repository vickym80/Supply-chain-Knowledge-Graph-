"""Structured audit logging for the GraphRAG API.

Every API call emits a structured JSON audit record containing:
    - correlation_id: request trace identifier
    - user_id: authenticated user subject
    - endpoint: path of the API call
    - method: HTTP method
    - request_summary: hashed or summarised request body
    - status_code: HTTP response code
    - duration_ms: request duration in milliseconds
    - entities_accessed: KPI / SKU / DC identifiers accessed

In production, wire the logger output to a SIEM or audit database.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger("audit")


def _hash_body(body: bytes) -> str:
    """SHA-256 hash of the request body for tamper-evident logging."""
    return hashlib.sha256(body).hexdigest()[:16]


def _extract_entities(body: bytes) -> dict[str, Any]:
    """Pull KPI, SKU, DC from request body if present (best-effort)."""
    try:
        data = json.loads(body)
        return {
            "kpi": data.get("target_kpi") or data.get("kpi"),
            "sku": (data.get("business_context") or {}).get("sku_id"),
            "dc": (data.get("business_context") or {}).get("dc_id"),
        }
    except Exception:  # noqa: BLE001
        return {}


def emit_audit_record(
    *,
    correlation_id: str,
    user_id: str,
    endpoint: str,
    method: str,
    request_hash: str,
    status_code: int,
    duration_ms: float,
    entities: Optional[dict[str, Any]] = None,
) -> None:
    record = {
        "event": "api_call",
        "correlation_id": correlation_id,
        "user_id": user_id,
        "endpoint": endpoint,
        "method": method,
        "request_hash": request_hash,
        "status_code": status_code,
        "duration_ms": round(duration_ms, 2),
        "entities_accessed": entities or {},
    }
    logger.info(json.dumps(record))


class AuditMiddleware(BaseHTTPMiddleware):
    """Middleware that emits one audit record per request.

    SSE / streaming endpoints are handled without buffering the body because
    BaseHTTPMiddleware's response-wrapping breaks StreamingResponse.
    """

    # Paths that return SSE streams — skip body buffering for these
    _STREAMING_PATHS = {"/v1/rca/explain/stream"}

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        start = time.perf_counter()
        correlation_id = request.headers.get("x-request-id", "")
        user_id = getattr(request.state, "user_id", "anonymous")

        is_sse = request.url.path in self._STREAMING_PATHS

        if is_sse:
            # Do NOT read/re-queue body — just pass through to avoid StreamingResponse conflict
            response = await call_next(request)
            duration_ms = (time.perf_counter() - start) * 1000
            emit_audit_record(
                correlation_id=correlation_id,
                user_id=user_id,
                endpoint=request.url.path,
                method=request.method,
                request_hash="stream",
                status_code=response.status_code,
                duration_ms=duration_ms,
            )
            return response

        # Non-streaming: read body for hashing then re-queue it for the handler
        body = await request.body()

        async def _receive():
            return {"type": "http.request", "body": body, "more_body": False}

        request._receive = _receive  # type: ignore[method-assign]

        entities = _extract_entities(body)
        request_hash = _hash_body(body)

        response = await call_next(request)

        duration_ms = (time.perf_counter() - start) * 1000
        emit_audit_record(
            correlation_id=correlation_id,
            user_id=user_id,
            endpoint=request.url.path,
            method=request.method,
            request_hash=request_hash,
            status_code=response.status_code,
            duration_ms=duration_ms,
            entities=entities,
        )
        return response
