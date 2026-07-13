"""LLM-powered entity linking for supply chain ontology.

Given embedding candidates from ChromaDB and the original query, uses the
LLM to disambiguate and confirm which ontology entities are referenced.
"""

from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel

from .prompt_templates import ENTITY_PROMPT

logger = logging.getLogger(__name__)


class ResolvedEntity(BaseModel):
    id: str
    name: Optional[str] = None
    label: Optional[str] = None
    confidence: float = 0.0


class EntityLinkingResult(BaseModel):
    resolved: list[ResolvedEntity] = []


async def link_entities_llm(
    query: str,
    candidates: list[dict],
    llm_client,  # type: ignore[type-arg]
) -> list[ResolvedEntity]:
    """Disambiguate embedding candidates using the LLM.

    Args:
        query: Original user query.
        candidates: Top-k candidates from ChromaDB similarity search.
            Each dict has: id, name, label, similarity_score.
        llm_client: An LLMClient instance.

    Returns:
        List of confirmed resolved entities with confidence scores.
    """
    if not candidates:
        return []
    system, user = ENTITY_PROMPT.render(query, candidates)
    try:
        result = await llm_client.structured_completion(
            system=system,
            user=user,
            output_schema=EntityLinkingResult,
        )
        return result.resolved
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM entity linking failed: %s", exc)
        # Return highest-similarity candidate as fallback
        best = candidates[0]
        return [ResolvedEntity(id=best["id"], confidence=best.get("similarity_score", 0.5))]
