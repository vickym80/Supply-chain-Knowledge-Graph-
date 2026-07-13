"""RCA orchestrator.

This module coordinates the baseline and causal root cause analysis steps and
produces a final ``RCAOutput`` object.  It relies on the functions in
``baseline_rca`` and ``causal_rca`` and provides a single entry point
``run_rca``.

The live ``POST /v1/rca/query`` endpoint (``graphrag_service/main.py``) calls
``run_baseline_rca``/``run_causal_rca`` directly rather than through this
orchestrator, since it needs to interleave path retrieval and recommendation
ranking around them. ``run_rca`` remains the entry point for running RCA
outside the FastAPI request path — e.g. the batch ATE re-estimation job,
offline scripts, and tests.
"""

from __future__ import annotations

from typing import List

from .schemas import RCAInput, RCAOutput
from .baseline_rca import run_baseline_rca
from .causal_rca import run_causal_rca
from .root_cause_ranker import rank_root_causes


def run_rca(rca_input: RCAInput) -> RCAOutput:
    """Execute root cause analysis on the supplied input.

    Args:
        rca_input: Input data including candidate paths and business context.

    Returns:
        An RCAOutput object containing ranked root causes and a summary.
    """
    # Baseline RCA to generate initial causes
    baseline_causes = run_baseline_rca(rca_input)
    # Causal RCA refinement: dispatches to DoWhy/EconML/GCM per path
    refined_causes = run_causal_rca(rca_input, baseline_causes)
    # Rank causes
    ranked_causes = rank_root_causes(refined_causes)
    # Compose summary (take top cause names)
    top_causes = [cause.root_cause for cause in ranked_causes[:3]]
    summary = (
        f"Top drivers impacting {rca_input.target_kpi.replace('_', ' ')}: "
        + ", ".join(top_causes)
        + "."
    )
    return RCAOutput(
        target_kpi=rca_input.target_kpi,
        rca_summary=summary,
        ranked_root_causes=ranked_causes,
        overall_confidence=0.8,
    )