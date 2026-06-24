"""LLM-powered intent and entity classification.

Replaces the hard-coded keyword matching in entity_resolver.py with a
provider-agnostic LLM call that uses structured output extraction.
"""

from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel

from .prompt_templates import INTENT_PROMPT

logger = logging.getLogger(__name__)


class ClassifiedIntent(BaseModel):
    intent: str = "causal_rca"
    kpi: Optional[str] = None
    entities: dict[str, str] = {}
    time_window: Optional[str] = None
    confidence: float = 0.0


async def classify_intent_llm(query: str, llm_client) -> ClassifiedIntent:  # type: ignore[return]
    """Use the LLM to classify query intent and extract entities.

    Falls back to returning a low-confidence default if the LLM call fails.
    """
    system, user = INTENT_PROMPT.render(query)
    try:
        result = await llm_client.structured_completion(
            system=system,
            user=user,
            output_schema=ClassifiedIntent,
        )
        result.confidence = 0.92
        return result
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM intent classification failed, using fallback: %s", exc)
        return ClassifiedIntent(confidence=0.0)
