"""Unit tests for entity resolver."""

from graphrag_service.entity_resolver import resolve_context


def test_resolve_context_simple():
    query = "Why did stockout rate increase for SKU_1001 in DC_EAST over the last 7 days?"
    ctx = resolve_context(query)
    assert ctx.intent == "causal_rca"
    assert ctx.target_kpi == "stockout_rate"
    assert ctx.resolved_entities.sku_id == "SKU_1001"
    assert ctx.resolved_entities.dc_id == "DC_EAST"
    assert ctx.time_window == "last_7_days"