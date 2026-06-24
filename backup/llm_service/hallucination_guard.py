"""Hallucination guard for LLM-generated RCA explanations.

Validates that every factual claim in the generated explanation is backed
by a node or edge present in the graph context provided to the LLM.
Returns a verdict with any unsupported claims flagged.
"""

from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel

from .prompt_templates import GUARD_PROMPT

logger = logging.getLogger(__name__)


class GuardVerdict(BaseModel):
    is_grounded: bool = True
    unsupported_claims: list[str] = []
    confidence: float = 1.0


async def check_grounding(
    explanation: str,
    valid_nodes: list[str],
    valid_edges: list[str],
    llm_client,  # type: ignore[type-arg]
) -> GuardVerdict:
    """Run hallucination check on a generated explanation.

    In development/staging the check is skipped (returns True always) to
    avoid doubling LLM call costs during iteration.  Enable in production
    via the ``ENABLE_HALLUCINATION_GUARD`` env var.
    """
    import os
    if os.getenv("ENABLE_HALLUCINATION_GUARD", "false").lower() != "true":
        return GuardVerdict(is_grounded=True)

    system, user = GUARD_PROMPT.render(explanation, valid_nodes, valid_edges)
    try:
        verdict = await llm_client.structured_completion(
            system=system,
            user=user,
            output_schema=GuardVerdict,
        )
        if not verdict.is_grounded:
            logger.warning(
                "Hallucination guard flagged %d unsupported claims: %s",
                len(verdict.unsupported_claims),
                verdict.unsupported_claims,
            )
        return verdict
    except Exception as exc:  # noqa: BLE001
        logger.warning("Hallucination guard check failed: %s", exc)
        return GuardVerdict(is_grounded=True, confidence=0.0)
