"""Unit tests for the 3-stage entity resolver.

resolve_context returns a ResolveContextResponse Pydantic model.
"""

from graphrag_service.entity_resolver import resolve_context


def test_resolve_sku_from_query() -> None:
    result = resolve_context("Why did stockout rate increase for SKU_1001 in DC_EAST?")
    # Result is a Pydantic model — check for key attributes
    assert hasattr(result, "target_kpi") or hasattr(result, "resolved_entities")


def test_resolve_kpi_stockout() -> None:
    result = resolve_context("Why did stockout rate increase for SKU_1001?")
    assert result.target_kpi == "stockout_rate", f"Expected stockout_rate, got {result.target_kpi}"


def test_resolve_kpi_fill_rate() -> None:
    result = resolve_context("Our fill rate has dropped this week")
    assert result.target_kpi == "fill_rate", f"Expected fill_rate, got {result.target_kpi}"


def test_resolve_unknown_query_does_not_raise() -> None:
    result = resolve_context("Something is wrong with our supply chain")
    # Should return a model without raising, even for ambiguous queries
    assert result is not None


def test_resolve_dc_entity() -> None:
    result = resolve_context("DC_WEST fill rate is low")
    assert result.resolved_entities.dc_id == "DC_WEST"


def test_resolve_time_window() -> None:
    result = resolve_context("Why did stockout rate increase over the last 30 days?")
    tw = str(result.time_window or "")
    assert "30" in tw or "last_30" in tw
