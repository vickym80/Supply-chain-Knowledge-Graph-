"""Root cause ranking utility.

This module contains a simple function to rank root causes by evidence score.
In a production system you might combine baseline feature importance,
causal effect estimates and business heuristics to produce a final rank.
"""

from __future__ import annotations

from typing import List

from .schemas import RCARootCause


def rank_root_causes(causes: List[RCARootCause]) -> List[RCARootCause]:
    """Return the causes sorted by evidence score in descending order."""
    return sorted(causes, key=lambda c: c.evidence_score, reverse=True)