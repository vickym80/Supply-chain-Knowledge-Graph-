"""Integration tests for the FastAPI endpoints.

Uses httpx.AsyncClient against the real app (no auth in dev mode).
Neo4j is the app's only graph data source (see `main._get_graph()`), so
this whole module requires a live, loaded Neo4j instance reachable via
the `.env` settings — run with `pytest -m neo4j`.
"""

import pytest
import pytest_asyncio
import httpx

pytest.importorskip("httpx")

pytestmark = pytest.mark.neo4j


@pytest.fixture(scope="module")
def app():
    from graphrag_service.main import create_app
    return create_app()


@pytest_asyncio.fixture(scope="module")
async def client(app):
    async with httpx.AsyncClient(app=app, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_health(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["version"] == "2.0.0"


@pytest.mark.asyncio
async def test_resolve_context_returns_kpi(client: httpx.AsyncClient) -> None:
    resp = await client.post(
        "/v1/rca/resolve-context",
        json={"query": "Why did stockout rate increase for SKU_1001 in DC_EAST?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    # Should resolve to stockout_rate KPI
    assert "stockout" in str(data).lower()


@pytest.mark.asyncio
async def test_retrieve_rca_context(client: httpx.AsyncClient) -> None:
    resp = await client.post(
        "/v1/rca/retrieve-context",
        json={
            "target_kpi": "stockout_rate",
            "business_context": {"sku_id": "SKU_1001", "dc_id": "DC_EAST"},
            "time_window": "last_7_days",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "retrieved_paths" in data
    assert len(data["retrieved_paths"]) > 0


@pytest.mark.asyncio
async def test_graph_nodes_returns_list(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/graph/nodes")
    assert resp.status_code == 200
    nodes = resp.json()
    assert isinstance(nodes, list)
    assert len(nodes) > 10


@pytest.mark.asyncio
async def test_graph_edges_returns_list(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/graph/edges")
    assert resp.status_code == 200
    edges = resp.json()
    assert isinstance(edges, list)


@pytest.mark.asyncio
async def test_dashboard_kpi_summary_shape(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/dashboard/kpi-summary")
    assert resp.status_code == 200
    data = resp.json()
    assert "kpis" in data
    assert len(data["kpis"]) == 4
    kpi = data["kpis"][0]
    assert "kpi_id" in kpi
    assert "current_value" in kpi
    assert "trend" in kpi
    assert len(kpi["trend"]) == 30


@pytest.mark.asyncio
async def test_llm_health_returns_provider(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/settings/llm-health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] in ("openai", "claude")
    assert "model" in data
    assert "status" in data


@pytest.mark.asyncio
async def test_ontology_info(client: httpx.AsyncClient) -> None:
    resp = await client.get("/v1/settings/ontology-info")
    assert resp.status_code == 200
    data = resp.json()
    assert "version" in data
    assert "node_count" in data
    assert data["node_count"] > 0


@pytest.mark.asyncio
async def test_unknown_kpi_returns_400(client: httpx.AsyncClient) -> None:
    resp = await client.post(
        "/v1/rca/retrieve-context",
        json={
            "target_kpi": "nonexistent_kpi_xyz",
            "business_context": {},
            "time_window": "last_7_days",
        },
    )
    assert resp.status_code == 400
