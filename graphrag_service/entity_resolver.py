"""Three-stage entity resolution for GraphRAG queries.

Stage 1 — Embedding similarity (always runs):
    Embed the query and search ChromaDB for top candidate ontology nodes.
    Return immediately if any candidate exceeds CONFIDENCE_THRESHOLD.

Stage 2 — LLM disambiguation (runs when Stage 1 confidence < threshold):
    Pass top-3 candidates and context to the configured LLM provider for
    precise entity linking with structured output extraction.

Stage 3 — Regex fallback (last resort):
    The original rule-based heuristics from v1.0. Preserves backward
    compatibility so all v1.0 tests continue to pass.

The public ``resolve_context()`` function is synchronous for backward
compatibility.  An async variant ``aresolve_context()`` is provided for
use in new async routes.
"""

from __future__ import annotations

import asyncio
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from .schemas import ConfidenceScores, ResolvedEntities, ResolveContextResponse

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.82

# ── KPI aliases (v1.0 preserved + extended) ───────────────────────────────────
KPI_ALIASES: dict[str, str] = {
    "stockout rate": "stockout_rate",
    "stockout": "stockout_rate",
    "oos": "stockout_rate",
    "out of stock": "stockout_rate",
    "availability": "stockout_rate",
    "fill rate": "fill_rate",
    "fillrate": "fill_rate",
    "fill_rate": "fill_rate",
    "otif": "otifd",
    "on-time in-full": "otifd",
    "on time in full": "otifd",
    "days of supply": "days_of_supply",
    "dos": "days_of_supply",
    "inventory cover": "days_of_supply",
    "perfect order": "perfect_order_rate",
    "supplier otd": "supplier_otd",
    "supplier on time": "supplier_otd",
}

INTENT_KEYWORDS = {
    "causal_rca": ["why", "cause", "root cause", "increase", "decrease", "dropped", "spiked", "impact"],
    "kpi_explanation": ["what is", "explain", "definition", "how is"],
}


# ── Stage 3: Regex fallback (v1.0 heuristics) ─────────────────────────────────

def _classify_intent_regex(query: str) -> str:
    q = query.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(kw in q for kw in keywords):
            return intent
    return "causal_rca"


def _resolve_kpi_regex(query: str) -> Optional[str]:
    q = query.lower()
    for alias, kpi in KPI_ALIASES.items():
        if alias in q:
            return kpi
    return None


def _resolve_entities_regex(query: str) -> ResolvedEntities:
    entities = ResolvedEntities()
    sku_match = re.search(r"sku[_-]?[0-9a-zA-Z]+", query, re.IGNORECASE)
    if sku_match:
        entities.sku_id = sku_match.group().upper().replace("-", "_")
    dc_match = re.search(r"dc[_-]?[0-9a-zA-Z]+", query, re.IGNORECASE)
    if dc_match:
        entities.dc_id = dc_match.group().upper().replace("-", "_")
    supplier_match = re.search(r"supplier[_-]?[a-zA-Z0-9]+", query, re.IGNORECASE)
    if supplier_match:
        entities.supplier = supplier_match.group()
    return entities


def _resolve_time_window_regex(query: str) -> Optional[str]:
    q = query.lower()
    m = re.search(r"last\s+(\d+)\s+days?", q)
    if m:
        return f"last_{m.group(1)}_days"
    if "last week" in q:
        return "last_week"
    if "last month" in q:
        return "last_30_days"
    return None


# ── Stage 1+2: Embedding + LLM pipeline ───────────────────────────────────────

@lru_cache(maxsize=1)
def _get_embedding_store():  # type: ignore[return]
    """Lazy-init embedding store; returns None if ChromaDB unavailable."""
    try:
        base = Path(__file__).resolve().parent.parent
        from .embedding_store import EmbeddingStore
        return EmbeddingStore(ontology_dir=base / "ontology", use_local=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Embedding store unavailable, falling back to regex: %s", exc)
        return None


def _search_kpi_semantic(query: str) -> Optional[tuple[str, float]]:
    store = _get_embedding_store()
    if not store:
        return None
    candidates = store.search(query, n_results=5, label_filter="KPI")
    if candidates and candidates[0]["similarity_score"] >= CONFIDENCE_THRESHOLD:
        return candidates[0]["id"], candidates[0]["similarity_score"]
    return None


def _search_entities_semantic(query: str) -> tuple[Optional[str], Optional[str], float]:
    """Returns (sku_id, dc_id, confidence)."""
    store = _get_embedding_store()
    if not store:
        return None, None, 0.0

    sku_id, dc_id = None, None
    best_conf = 0.0

    for label in ("SKU", "DistributionCenter"):
        candidates = store.search(query, n_results=3, label_filter=label)
        if candidates and candidates[0]["similarity_score"] >= CONFIDENCE_THRESHOLD:
            node_id = candidates[0]["id"]
            conf = candidates[0]["similarity_score"]
            best_conf = max(best_conf, conf)
            if label == "SKU":
                sku_id = node_id
            else:
                dc_id = node_id

    return sku_id, dc_id, best_conf


# ── Public interface ───────────────────────────────────────────────────────────

def resolve_context(query: str) -> ResolveContextResponse:
    """Synchronous entry point — safe to call from non-async contexts only.

    FastAPI async endpoints must call ``await aresolve_context(query)`` directly
    so that Stage 2 LLM disambiguation is not bypassed.  Calling this function
    from inside a running event loop will raise RuntimeError on Python 3.10+.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # Guard: callers inside an async context should use aresolve_context
            raise RuntimeError(
                "resolve_context() called inside a running event loop. "
                "Use 'await aresolve_context(query)' instead."
            )
        return loop.run_until_complete(aresolve_context(query))
    except RuntimeError:
        raise
    except Exception:  # noqa: BLE001
        return _resolve_context_sync(query)


def _resolve_context_sync(query: str) -> ResolveContextResponse:
    """Pure synchronous resolution (Stage 1 + Stage 3, no LLM)."""
    intent = _classify_intent_regex(query)

    # Stage 1 for KPI
    kpi_result = _search_kpi_semantic(query)
    if kpi_result:
        kpi, kpi_conf = kpi_result
    else:
        kpi = _resolve_kpi_regex(query)
        kpi_conf = 0.5 if kpi else 0.0

    # Stage 1 for entities
    sku_sem, dc_sem, entity_conf = _search_entities_semantic(query)
    regex_entities = _resolve_entities_regex(query)

    entities = ResolvedEntities(
        sku_id=sku_sem or regex_entities.sku_id,
        dc_id=dc_sem or regex_entities.dc_id,
        supplier=regex_entities.supplier,
    )
    time_window = _resolve_time_window_regex(query)

    return ResolveContextResponse(
        intent=intent,
        target_kpi=kpi,
        resolved_entities=entities,
        time_window=time_window,
        confidence_scores=ConfidenceScores(
            intent=0.85,
            kpi=kpi_conf,
            entities=entity_conf if (sku_sem or dc_sem) else 0.5,
            time_window=0.9 if time_window else None,
        ),
    )


async def aresolve_context(query: str) -> ResolveContextResponse:
    """Async three-stage resolution pipeline."""
    intent = _classify_intent_regex(query)

    # Stage 1: Embedding similarity
    kpi_result = _search_kpi_semantic(query)
    sku_sem, dc_sem, entity_conf = _search_entities_semantic(query)

    kpi: Optional[str]
    kpi_conf: float

    if kpi_result and kpi_result[1] >= CONFIDENCE_THRESHOLD:
        kpi, kpi_conf = kpi_result
    else:
        # Stage 2: LLM disambiguation for KPI (if LLM available)
        kpi = await _llm_resolve_kpi(query)
        kpi_conf = 0.88 if kpi else 0.0
        if not kpi:
            # Stage 3: Regex fallback
            kpi = _resolve_kpi_regex(query)
            kpi_conf = 0.5 if kpi else 0.0

    regex_entities = _resolve_entities_regex(query)
    entities = ResolvedEntities(
        sku_id=sku_sem or regex_entities.sku_id,
        dc_id=dc_sem or regex_entities.dc_id,
        supplier=regex_entities.supplier,
    )
    time_window = _resolve_time_window_regex(query)

    return ResolveContextResponse(
        intent=intent,
        target_kpi=kpi,
        resolved_entities=entities,
        time_window=time_window,
        confidence_scores=ConfidenceScores(
            intent=0.9,
            kpi=kpi_conf,
            entities=entity_conf if (sku_sem or dc_sem) else 0.5,
            time_window=0.9 if time_window else None,
        ),
    )


async def _llm_resolve_kpi(query: str) -> Optional[str]:
    """Stage 2: Use LLM to confirm or correct a weak embedding match."""
    try:
        from config.settings import get_settings
        from llm_service.llm_factory import get_llm_client
        settings = get_settings()
        llm = get_llm_client(settings)

        store = _get_embedding_store()
        candidates = store.search(query, n_results=3, label_filter="KPI") if store else []

        from llm_service.entity_linker import link_entities_llm
        resolved = await link_entities_llm(query, candidates, llm)
        if resolved:
            return resolved[0].id
    except Exception as exc:  # noqa: BLE001
        logger.debug("LLM KPI resolution failed: %s", exc)
    return None
