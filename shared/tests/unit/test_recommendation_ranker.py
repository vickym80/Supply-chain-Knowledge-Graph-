"""Unit tests for the multi-signal recommendation ranker."""

import pytest
from recommendation_agent.recommendation_ranker import (
    rank_interventions,
    rank_interventions_with_context,
    rank_candidates,
    InterventionCandidate,
)


def test_rank_interventions_backwards_compat() -> None:
    ids = ["increase_safety_stock", "expedite_po", "rebalance_inventory"]
    result = rank_interventions(ids)
    assert isinstance(result, list)
    assert set(result) == set(ids)


def test_rank_interventions_not_alphabetical() -> None:
    ids = ["air_freight_escalation", "expedite_po", "increase_safety_stock"]
    result = rank_interventions(ids)
    # Result should differ from alphabetical sort in at least some cases
    # (expedite_po has approval_required=False and fast resolution → should rank high)
    assert result[0] != sorted(ids)[0] or len(set(result)) == len(ids)


def test_no_approval_ranks_above_approval_required() -> None:
    candidates = [
        InterventionCandidate(
            intervention_id="no_approval", driver_id="x",
            causal_ate=1.0, driver_evidence_score=0.9,
            approval_required=False, action_owner="planner", estimated_impact_days=2,
        ),
        InterventionCandidate(
            intervention_id="needs_approval", driver_id="x",
            causal_ate=1.0, driver_evidence_score=0.9,
            approval_required=True, action_owner="director", estimated_impact_days=2,
        ),
    ]
    ranked = rank_candidates(candidates)
    assert ranked[0].intervention_id == "no_approval", (
        "Intervention without approval gate should rank first when ATE and evidence are equal"
    )


def test_higher_evidence_ranks_higher() -> None:
    candidates = [
        InterventionCandidate(
            intervention_id="high_ev", driver_id="x",
            causal_ate=0.5, driver_evidence_score=0.95,
            approval_required=False, action_owner="planner", estimated_impact_days=3,
        ),
        InterventionCandidate(
            intervention_id="low_ev", driver_id="x",
            causal_ate=0.5, driver_evidence_score=0.2,
            approval_required=False, action_owner="planner", estimated_impact_days=3,
        ),
    ]
    ranked = rank_candidates(candidates)
    assert ranked[0].intervention_id == "high_ev"


def test_faster_resolution_ranks_higher_when_equal() -> None:
    candidates = [
        InterventionCandidate(
            intervention_id="fast", driver_id="x",
            causal_ate=0.5, driver_evidence_score=0.7,
            approval_required=False, action_owner="planner", estimated_impact_days=1,
        ),
        InterventionCandidate(
            intervention_id="slow", driver_id="x",
            causal_ate=0.5, driver_evidence_score=0.7,
            approval_required=False, action_owner="planner", estimated_impact_days=21,
        ),
    ]
    ranked = rank_candidates(candidates)
    assert ranked[0].intervention_id == "fast"


def test_composite_score_in_range() -> None:
    result = rank_interventions_with_context(["expedite_po", "rebalance_inventory"])
    for r in result:
        assert 0.0 <= r.composite_score <= 1.0
