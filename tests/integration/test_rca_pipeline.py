"""End-to-end RCA pipeline integration test.

Runs the full pipeline: mock Databricks → baseline RCA → causal RCA → output.
Does NOT require external services (all data is synthetic deterministic).
"""

import pathlib
import pytest

BASE = pathlib.Path(__file__).resolve().parent.parent.parent


@pytest.fixture(scope="module")
def rca_input():
    from rca_agent.schemas import CandidatePathInput, RCAInput
    return RCAInput(
        target_kpi="stockout_rate",
        business_context={"sku_id": "SKU_1001", "dc_id": "DC_EAST"},
        candidate_paths=[
            CandidatePathInput(
                path_id="path_001",
                candidate_treatments=["supplier_lead_time_days"],
                candidate_confounders=["demand_units"],
                mediators=["inbound_delay_hours", "dc_on_hand_units"],
                required_features=["supplier_lead_time_days", "inbound_delay_hours", "dc_on_hand_units", "stockout_flag"],
                gold_tables=["supply_lead_times", "inventory_daily"],
                recommended_causal_methods=["dowhy_backdoor_adjustment"],
            ),
            CandidatePathInput(
                path_id="path_002",
                candidate_treatments=["forecast_error_pct"],
                candidate_confounders=["demand_units"],
                mediators=["inventory_cover_days"],
                required_features=["forecast_error_pct", "demand_units", "inventory_cover_days", "fill_rate"],
                gold_tables=["demand_signal", "inventory_daily"],
                recommended_causal_methods=["dowhy_backdoor_adjustment"],
            ),
        ],
    )


def test_baseline_rca_returns_root_causes(rca_input) -> None:
    from rca_agent.baseline_rca import run_baseline_rca
    causes = run_baseline_rca(rca_input)
    assert len(causes) == 2
    for rc in causes:
        assert 0.0 <= rc.evidence_score <= 1.0
        assert rc.root_cause in ("supplier_lead_time_days", "forecast_error_pct")


def test_baseline_rca_is_deterministic(rca_input) -> None:
    from rca_agent.baseline_rca import run_baseline_rca
    r1 = run_baseline_rca(rca_input)
    r2 = run_baseline_rca(rca_input)
    assert [rc.evidence_score for rc in r1] == [rc.evidence_score for rc in r2], (
        "baseline_rca is not deterministic — check for random.uniform calls"
    )


def test_baseline_rca_sorted_descending(rca_input) -> None:
    from rca_agent.baseline_rca import run_baseline_rca
    causes = run_baseline_rca(rca_input)
    scores = [rc.evidence_score for rc in causes]
    assert scores == sorted(scores, reverse=True), "Root causes not sorted by evidence_score descending"


def test_causal_rca_preserves_root_causes(rca_input) -> None:
    from rca_agent.baseline_rca import run_baseline_rca
    from rca_agent.causal_rca import run_causal_rca
    baseline = run_baseline_rca(rca_input)
    refined = run_causal_rca(rca_input, baseline)
    # Same number of root causes before and after
    assert len(refined) == len(baseline)
    # All original root causes are present
    original_ids = {rc.root_cause for rc in baseline}
    refined_ids = {rc.root_cause for rc in refined}
    assert original_ids == refined_ids


def test_full_rca_orchestrator(rca_input) -> None:
    from rca_agent.rca_orchestrator import run_rca
    output = run_rca(rca_input)
    assert output.target_kpi == "stockout_rate"
    assert len(output.ranked_root_causes) > 0
    assert len(output.rca_summary) > 0
    assert 0.0 <= output.overall_confidence <= 1.0
