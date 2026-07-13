"""FastAPI application — Supply Chain Causal GraphRAG Service v2.0.

Endpoints (all under /v1/):
    POST /v1/auth/token                — obtain bearer token
    POST /v1/rca/resolve-context       — parse query to structured context
    POST /v1/rca/retrieve-context      — retrieve ranked causal paths
    POST /v1/rca/explain/stream        — stream LLM explanation (SSE)
    GET  /v1/graph/nodes               — all ontology nodes (for React Flow)
    GET  /v1/graph/edges               — all ontology edges (for React Flow)
    GET  /v1/graph/evidence-summary    — evidence-record counts per driver
    GET  /v1/graph/evidence/{node_id}  — dated evidence records for one driver
    GET  /v1/dashboard/kpi-summary     — latest KPI values + trend
    GET  /v1/settings/llm-health       — test LLM provider connectivity
    GET  /v1/health                    — service health check
"""

from __future__ import annotations

import logging
import os
import uuid

# Must be set before any C-extension (XGBoost, PyTorch/sentence-transformers) loads OpenMP.
# Both load their own libomp.dylib; without this guard the two runtimes corrupt each other
# at runtime and produce a SIGSEGV during XGBoost fit().
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Any, AsyncGenerator, Optional

import networkx as nx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRouter
from fastapi.security import OAuth2PasswordRequestForm

from config.settings import Settings, get_settings
from observability.logging import configure_logging
from observability.metrics import metrics_response
from .audit_log import AuditMiddleware
from .auth import Token, TokenData, login_for_access_token
from .context_packer import OntologyMappings, pack_path
from .entity_resolver import aresolve_context
from .graph_cache import get_graph_cache
from .hybrid_retriever import retrieve_paths
from .rbac import require_admin, require_analyst
from .schemas import (
    ResolveContextRequest,
    ResolveContextResponse,
    RetrieveRcaContextRequest,
    RetrieveRcaContextResponse,
    RetrievedPath,
)

logger = logging.getLogger(__name__)


# ── Startup / cached resources ─────────────────────────────────────────────────

def _get_graph() -> nx.DiGraph:
    """Return the in-memory ontology graph, built from live Neo4j — the only
    source. There is no YAML/NetworkX-file fallback: if Neo4j is unreachable
    this raises, and since `lifespan()` pre-warms this cache at startup, the
    app fails fast at boot rather than silently serving stale local data.

    Unlike the old bare `@lru_cache(maxsize=1)`, this is refreshable without
    a process restart — see `POST /v1/admin/graph/refresh` and
    `graph_cache.GraphCache`.
    """
    client = _get_neo4j_client()
    if client is None:
        raise RuntimeError(
            "Neo4j is required but unreachable — cannot build the ontology graph. "
            "Check NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD in .env and that the "
            "database is running and loaded (see docs/neo4j_data_model.md)."
        )
    return get_graph_cache().get(client)


@lru_cache(maxsize=1)
def _get_mappings() -> OntologyMappings:
    return OntologyMappings()


@lru_cache(maxsize=1)
def _get_neo4j_client():
    """Build a Neo4jClient from settings, or None if unreachable.

    Neo4j is the single source of truth for graph data: `_get_graph()`
    requires this client to build the in-memory ontology graph, and
    `retrieve_paths()` uses it for live Cypher path queries in addition
    to DFS over that same Neo4j-sourced in-memory graph. If this returns
    None, `_get_graph()` raises rather than substituting local YAML data.
    """
    settings = get_settings()
    try:
        from graph_loader.neo4j_client import Neo4jClient
        client = Neo4jClient(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password.get_secret_value(),
            database=settings.neo4j_database,
            max_pool_size=settings.neo4j_max_pool_size,
        )
        if not client.health_check():
            logger.warning("Neo4j health check failed for %s", settings.neo4j_uri)
            client.close()
            return None
        return client
    except Exception as exc:  # noqa: BLE001
        logger.warning("Neo4j client unavailable: %s", exc)
        return None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Fail fast in production if Databricks isn't configured: serving
    # synthetic RCA data silently in what's supposed to be a live deployment
    # is worse than refusing to start (mirrors the Neo4j fail-fast below).
    cfg = get_settings()
    if cfg.is_production():
        from rca_agent.databricks_client import _is_databricks_configured
        if not _is_databricks_configured():
            raise RuntimeError(
                "environment=production requires Databricks to be configured "
                "(DATABRICKS_HOST/DATABRICKS_HTTP_PATH/DATABRICKS_TOKEN in .env) — "
                "refusing to start and silently serve synthetic RCA data in production."
            )

    # Pre-warm all caches so the first request is not cold. Neo4j client
    # must be built before the graph, since the graph is fetched from it.
    _get_neo4j_client()
    _get_graph()
    _get_mappings()
    # Trigger sentence-transformer + ChromaDB load at startup, not on first request
    try:
        from .entity_resolver import _get_embedding_store
        _get_embedding_store()
    except Exception:  # noqa: BLE001
        pass

    from infrastructure.scheduler import start_scheduler, stop_scheduler
    start_scheduler(_get_neo4j_client)

    yield

    stop_scheduler()
    client = _get_neo4j_client()
    if client is not None:
        client.close()


# ── App factory ────────────────────────────────────────────────────────────────

def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level)

    app = FastAPI(
        title="Supply Chain Causal GraphRAG",
        version="2.0.0",
        description="Enterprise-grade causal GraphRAG for supply chain RCA",
        lifespan=lifespan,
    )

    # CORS — restricted to configured origins only
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    # Audit logging middleware
    app.add_middleware(AuditMiddleware)

    # Correlation ID middleware
    @app.middleware("http")
    async def _correlation_id(request: Request, call_next: Any) -> Response:
        rid = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.correlation_id = rid
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    # Mount versioned router
    app.include_router(_build_v1_router(), prefix="/v1")

    # Prometheus scrape target — root-level by convention, not under /v1
    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        body, content_type = metrics_response()
        return Response(content=body, media_type=content_type)

    return app


# ── Versioned router ───────────────────────────────────────────────────────────

def _build_v1_router() -> APIRouter:
    router = APIRouter()

    # ── Auth ──────────────────────────────────────────────────────────────────

    @router.post("/auth/token", response_model=Token, tags=["auth"])
    async def token(
        form_data: OAuth2PasswordRequestForm = Depends(),
        settings: Settings = Depends(get_settings),
    ) -> Token:
        return await login_for_access_token(form_data, settings)

    # ── Health ─────────────────────────────────────────────────────────────────

    @router.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "2.0.0"}

    # ── Admin ──────────────────────────────────────────────────────────────────

    @router.post("/admin/graph/refresh", tags=["admin"])
    async def refresh_graph(
        _user: TokenData = Depends(require_admin),
    ) -> dict[str, Any]:
        """Force an immediate rebuild of the in-memory ontology graph from
        Neo4j, without restarting the process. Call this after loading new
        data (``graph_loader.load_all`` or the incremental sync job) to make
        it visible to RCA queries right away, instead of waiting for the
        next scheduled refresh tick."""
        client = _get_neo4j_client()
        if client is None:
            raise HTTPException(status_code=503, detail="Neo4j unreachable — cannot refresh graph")
        graph = get_graph_cache().refresh(client)
        return {
            "status": "refreshed",
            "node_count": graph.number_of_nodes(),
            "edge_count": graph.number_of_edges(),
            "built_at": get_graph_cache().built_at.isoformat() if get_graph_cache().built_at else None,
        }

    # ── RCA endpoints ──────────────────────────────────────────────────────────

    @router.post("/rca/resolve-context", response_model=ResolveContextResponse, tags=["rca"])
    async def post_resolve_context(
        request: ResolveContextRequest,
        _user: TokenData = Depends(require_analyst),
    ) -> ResolveContextResponse:
        return await aresolve_context(request.query)

    @router.post("/rca/retrieve-context", response_model=RetrieveRcaContextResponse, tags=["rca"])
    async def post_retrieve_rca_context(
        request: RetrieveRcaContextRequest,
        _user: TokenData = Depends(require_analyst),
    ) -> RetrieveRcaContextResponse:
        G = _get_graph()
        mappings = _get_mappings()
        if request.target_kpi not in G.nodes:
            raise HTTPException(status_code=400, detail=f"Unknown KPI: {request.target_kpi}")
        scored_paths = retrieve_paths(
            G, request.target_kpi,
            business_context=request.business_context,
            max_paths=request.max_paths or 5,
            max_depth=5,
            neo4j_client=_get_neo4j_client(),
        )
        retrieved: list[RetrievedPath] = [pack_path(path, G, mappings, sc) for path, sc in scored_paths]
        resolved = {
            "sku": {"sku_id": request.business_context.get("sku_id"), "name": None, "category": None},
            "distribution_center": {"dc_id": request.business_context.get("dc_id"), "region": None},
            "time_window": request.time_window,
        }
        return RetrieveRcaContextResponse(
            intent="causal_rca",
            target_kpi={"id": request.target_kpi, "name": request.target_kpi.replace("_", " ").title()},
            resolved_entities=resolved,
            retrieved_paths=retrieved,
        )

    @router.post("/rca/explain/stream", tags=["rca"])
    async def stream_explanation(
        request: Request,
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> StreamingResponse:
        body = await request.json()
        query = body.get("query", "")
        rca_summary = body.get("rca_summary", "")
        root_causes = body.get("ranked_root_causes", [])
        rca_context = (
            f"{rca_summary}\n\n"
            + "\n".join(
                f"- {rc.get('root_cause','').replace('_',' ')}: "
                f"evidence={rc.get('evidence_score',0):.2f}"
                + (f", ATE={rc['causal_effect']['estimate']:.3f}" if rc.get("causal_effect") else "")
                for rc in root_causes[:5]
            )
        )

        async def _generate() -> AsyncGenerator[str, None]:
            try:
                from llm_service.llm_factory import get_llm_client
                client = get_llm_client(settings)
                async for token in client.stream_explanation(
                    rca_context=rca_context,
                    query=query,
                ):
                    yield f"data: {token}\n\n"
            except Exception:
                yield f"data: {rca_summary}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_generate(), media_type="text/event-stream")

    # ── Graph endpoints (for UI React Flow) ────────────────────────────────────

    @router.get("/graph/nodes", tags=["graph"])
    async def get_graph_nodes(
        _user: TokenData = Depends(require_analyst),
    ) -> list[dict[str, Any]]:
        G = _get_graph()
        _skip = {"name", "label", "description"}
        nodes = []
        for node_id, attrs in G.nodes(data=True):
            category = attrs.get("label", "Unknown")
            nodes.append({
                "id": node_id,
                "name": attrs.get("name", node_id),
                "label": category,       # ontology type string
                "category": category,    # same value — used by UI for colour + filter
                "description": attrs.get("description", ""),
                "properties": {k: v for k, v in attrs.items() if k not in _skip},
            })
        return nodes

    @router.get("/graph/edges", tags=["graph"])
    async def get_graph_edges(
        _user: TokenData = Depends(require_analyst),
    ) -> list[dict[str, Any]]:
        G = _get_graph()
        edges = []
        for i, (src, tgt, attrs) in enumerate(G.edges(data=True)):
            edges.append({
                "id": f"{src}--{tgt}--{i}",
                "source": src,
                "target": tgt,
                "relation": attrs.get("type", "RELATES_TO"),
                "confidence": attrs.get("confidence") if attrs.get("confidence") is not None else 0.5,
                "ate_estimate": attrs.get("ate_estimate"),
                "ate_ci_lower": attrs.get("ate_ci_lower"),
                "ate_ci_upper": attrs.get("ate_ci_upper"),
                "is_validated": bool(attrs.get("is_validated", False)),
            })
        return edges

    @router.get("/graph/evidence-summary", tags=["graph"])
    async def get_evidence_summary(
        _user: TokenData = Depends(require_analyst),
    ) -> dict[str, dict[str, Any]]:
        """Evidence-record counts per driver/mediator — powers the Graph
        Explorer's Investigation Surface mode. Sourced from mock instance
        data (`InstanceRecord`-labeled nodes), outside the core-ontology
        scope `_get_graph()` uses, so this queries Neo4j directly."""
        client = _get_neo4j_client()
        if client is None:
            logger.warning("Evidence summary requested but Neo4j client is unavailable")
            return {}
        from .cypher_templates import EVIDENCE_SUMMARY_QUERY
        rows = client.run_query(EVIDENCE_SUMMARY_QUERY, {})
        return {
            row["driver_id"]: {"count": row["evidence_count"], "latest_date": row["latest_date"]}
            for row in rows
            if row.get("driver_id")
        }

    @router.get("/graph/evidence/{node_id}", tags=["graph"])
    async def get_driver_evidence(
        node_id: str,
        _user: TokenData = Depends(require_analyst),
    ) -> list[dict[str, Any]]:
        """Dated evidence records for a single driver/mediator node."""
        client = _get_neo4j_client()
        if client is None:
            logger.warning("Driver evidence requested but Neo4j client is unavailable")
            return []
        from .cypher_templates import DRIVER_EVIDENCE_QUERY
        return client.run_query(DRIVER_EVIDENCE_QUERY, {"driver_id": node_id})

    # ── Dashboard endpoint ─────────────────────────────────────────────────────

    @router.get("/dashboard/kpi-summary", tags=["dashboard"])
    async def get_kpi_summary(
        _user: TokenData = Depends(require_analyst),
    ) -> dict[str, Any]:
        import datetime
        import math
        # Deterministic synthetic data (seeded by date so it's stable within a day)
        day = datetime.date.today().toordinal()
        def _det(seed: int, lo: float, hi: float) -> float:
            v = (math.sin(seed * 127.1 + day * 0.3) + 1) / 2
            return round(lo + v * (hi - lo), 3)

        kpi_defs = [
            {"kpi_id": "stockout_rate", "display_name": "Stockout Rate", "unit": "%", "direction": "lower_is_better", "lo": 0.03, "hi": 0.10},
            {"kpi_id": "fill_rate", "display_name": "Fill Rate", "unit": "%", "direction": "higher_is_better", "lo": 0.88, "hi": 0.98},
            {"kpi_id": "otifd", "display_name": "OTIF", "unit": "%", "direction": "higher_is_better", "lo": 0.87, "hi": 0.96},
            {"kpi_id": "days_of_supply", "display_name": "Days of Supply", "unit": "days", "direction": "higher_is_better", "lo": 8.0, "hi": 28.0},
        ]
        kpis = []
        for i, kd in enumerate(kpi_defs):
            current = _det(i * 7, kd["lo"], kd["hi"])
            baseline = _det(i * 7 + 3, kd["lo"], kd["hi"])
            delta = round(current - baseline, 4)
            delta_pct = round(delta / (baseline + 1e-9), 4)
            is_lower = kd["direction"] == "lower_is_better"
            good_thresh = kd["lo"] + (kd["hi"] - kd["lo"]) * 0.3 if is_lower else kd["hi"] - (kd["hi"] - kd["lo"]) * 0.3
            # M3 fix: use hi/lo thresholds correctly; removed arbitrary *0.8 coefficient
            if is_lower:
                status = "good" if current < good_thresh else ("warning" if current < kd["hi"] else "danger")
            else:
                status = "good" if current > good_thresh else ("warning" if current > kd["lo"] else "danger")
            trend = [
                {"date": (datetime.date.today() - datetime.timedelta(days=29 - j)).isoformat(),
                 "value": _det(i * 7 + j, kd["lo"], kd["hi"])}
                for j in range(30)
            ]
            kpis.append({
                "kpi_id": kd["kpi_id"],
                "display_name": kd["display_name"],
                "current_value": current,
                "baseline_value": baseline,
                "delta": delta,
                "delta_pct": delta_pct,
                "unit": kd["unit"],
                "direction": kd["direction"],
                "status": status,
                "trend": trend,
            })

        # Anomaly: flag stockout if above threshold
        anomalies = []
        stockout = kpis[0]
        if stockout["current_value"] > 0.07:
            anomalies.append({
                "kpi_id": "stockout_rate",
                "sku_id": "SKU_1001",
                "dc_id": "DC_EAST",
                "severity": "high",
                "message": f"Stockout rate for SKU_1001 at DC_EAST is {stockout['current_value']*100:.1f}% — +{abs(stockout['delta'])*100:.1f}pp vs baseline.",
                "detected_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            })

        return {"kpis": kpis, "anomalies": anomalies, "recent_rca_runs": []}

    # ── Full RCA pipeline ─────────────────────────────────────────────────────

    @router.post("/rca/query", tags=["rca"])
    async def post_rca_query(
        request: Request,
        _user: TokenData = Depends(require_analyst),
    ) -> dict[str, Any]:
        """Single-call RCA endpoint: resolve → retrieve → score → estimate → rank."""
        import time
        from graphrag_service.path_scorer import score_path_with_breakdown
        from graphrag_service.path_depth_advisor import explain_hop_depth
        from rca_agent.schemas import CandidatePathInput, RCAInput
        from rca_agent.baseline_rca import run_baseline_rca
        from rca_agent.causal_rca import run_causal_rca
        from recommendation_agent.recommendation_ranker import rank_interventions_with_context

        body = await request.json()
        query: str = body.get("query", "")
        if not query:
            raise HTTPException(status_code=422, detail="query is required")

        G = _get_graph()
        mappings = _get_mappings()
        lifecycle: list[dict[str, Any]] = []

        # ── Stage 1: Entity resolution (C2: await so LLM Stage 2 runs) ────────
        t0 = time.perf_counter()
        resolved = await aresolve_context(query)
        kpi_conf = resolved.confidence_scores.kpi if resolved.confidence_scores else 0.0
        lifecycle.append({
            "stage": "entity_resolution",
            "method": "embedding+llm" if kpi_conf >= 0.82 else "regex_fallback",
            "duration_ms": round((time.perf_counter() - t0) * 1000),
            "entities": {
                "kpi": resolved.target_kpi,
                "sku_id": resolved.resolved_entities.sku_id if resolved.resolved_entities else None,
                "dc_id": resolved.resolved_entities.dc_id if resolved.resolved_entities else None,
            },
            "confidence": round(kpi_conf, 3),
        })

        kpi = resolved.target_kpi or "stockout_rate"
        business_context: dict[str, str] = {
            "sku_id": (resolved.resolved_entities.sku_id or "") if resolved.resolved_entities else "",
            "dc_id": (resolved.resolved_entities.dc_id or "") if resolved.resolved_entities else "",
        }
        time_window = resolved.time_window or "last_7_days"

        # ── Stage 2+3: Path retrieval + 6-signal scoring (C1: pass context) ───
        t1 = time.perf_counter()
        scored_candidates = retrieve_paths(
            G, kpi,
            business_context=business_context,
            time_window=time_window,
            max_paths=5,
            max_depth=5,
            neo4j_client=_get_neo4j_client(),
        )
        path_pairs: list[tuple[list[str], Any, Any]] = []
        for path, _hybrid_rank_score in scored_candidates:
            bd = score_path_with_breakdown(
                G, path,
                business_context=business_context,
                target_kpi=kpi,
                time_window=time_window,
            )
            packed = pack_path(path, G, mappings, bd.composite)
            path_pairs.append((path, packed, bd))

        lifecycle.append({
            "stage": "path_retrieval_and_scoring",
            "method": "hybrid_retrieval(networkx+neo4j) + 6signal_scorer",
            "duration_ms": round((time.perf_counter() - t1) * 1000),
            "paths_found": len(path_pairs),
            "top_score": round(path_pairs[0][2].composite, 3) if path_pairs else 0,
        })

        # ── Stage 4: Causal estimation ────────────────────────────────────────
        t2 = time.perf_counter()
        rca_input = RCAInput(
            target_kpi=kpi,
            business_context=business_context,
            candidate_paths=[
                CandidatePathInput(
                    path_id=packed.path_id,
                    candidate_treatments=packed.candidate_treatments,
                    candidate_confounders=packed.candidate_confounders,
                    mediators=packed.mediators,
                    required_features=packed.required_features,
                    gold_tables=packed.gold_tables,
                    recommended_causal_methods=packed.recommended_causal_methods,
                )
                for _, packed, _ in path_pairs
            ],
        )
        baseline = run_baseline_rca(rca_input)
        refined = run_causal_rca(rca_input, baseline)
        lifecycle.append({
            "stage": "causal_estimation",
            "method": "dowhy_backdoor",
            "duration_ms": round((time.perf_counter() - t2) * 1000),
            "root_causes_identified": len(refined),
        })

        # ── Stage 5: Recommendation ranking (H4: ranker now wired) ───────────
        t3 = time.perf_counter()
        ranked_root_causes: list[dict[str, Any]] = []
        for rc in refined:
            ate = rc.causal_effect.estimate if rc.causal_effect else 0.0
            interventions = rank_interventions_with_context(
                intervention_ids=rc.recommended_actions or [],
                driver_id=rc.root_cause,
                causal_ate=ate,
                driver_evidence_score=rc.evidence_score,
            )
            rc_dict = rc.model_dump()
            rc_dict["recommended_actions"] = [r.intervention_id for r in interventions]
            rc_dict["intervention_rankings"] = [
                {
                    "id": r.intervention_id,
                    "composite_score": r.composite_score,
                    "causal_evidence_weight": r.causal_evidence_weight,
                    "impact_score": r.impact_score,
                    "feasibility_score": r.feasibility_score,
                    "lead_time_score": r.lead_time_score,
                    "approval_required": r.approval_required,
                    "action_owner": r.action_owner,
                    "estimated_impact_days": r.estimated_impact_days,
                    "rationale": r.rationale,
                }
                for r in interventions
            ]
            ranked_root_causes.append(rc_dict)

        lifecycle.append({
            "stage": "recommendation_ranking",
            "method": "multi_signal_ranker",
            "duration_ms": round((time.perf_counter() - t3) * 1000),
        })
        lifecycle.append({
            "stage": "llm_explanation",
            "method": "openai_gpt4o_mini_stream",
            "duration_ms": 0,
            "streaming": True,
        })

        # ── L4 fix: overall_confidence weighted by p_value robustness ─────────
        def _robustness_weighted_confidence(rc_list: list) -> float:
            if not rc_list:
                return 0.0
            total_w, weighted_sum = 0.0, 0.0
            for rc in rc_list:
                if rc.causal_effect and rc.causal_effect.p_value is not None:
                    p = rc.causal_effect.p_value
                else:
                    p = 1.0  # unavailable/absent p-value → treat as non-significant, not falsely confident
                robustness = max(0.0, 1.0 - p)
                w = rc.evidence_score * (0.5 + 0.5 * robustness)
                weighted_sum += rc.evidence_score * w
                total_w += w
            return round(weighted_sum / total_w, 3) if total_w else 0.0

        # ── Hop-depth analysis ─────────────────────────────────────────────────
        all_raw_paths = [p for p, _, _ in path_pairs]
        path_depth_analyses = []
        for path, packed, bd in path_pairs:
            expl = explain_hop_depth(path, packed.path_id, G, all_raw_paths)
            path_depth_analyses.append({
                "path_id": packed.path_id,
                "hops": expl.hops,
                "root_cause": expl.root_cause,
                "target_kpi": expl.target_kpi,
                "confidence_per_hop": expl.confidence_per_hop,
                "geometric_mean_confidence": expl.geometric_mean_confidence,
                "cumulative_lag_days": expl.cumulative_lag_days,
                "data_coverage_pct": expl.data_coverage_pct,
                "simplicity_score": expl.simplicity_score,
                "method_recommendation": expl.method_recommendation,
                "depth_rationale": expl.depth_rationale,
                "shorter_path_exists": expl.shorter_path_exists,
                "shorter_path_reason": expl.shorter_path_reason,
                "longer_path_exists": expl.longer_path_exists,
                "longer_path_reason": expl.longer_path_reason,
                "score_breakdown": {
                    "entity_match": bd.entity_match,
                    "causal_confidence": bd.causal_confidence,
                    "data_recency": bd.data_recency,
                    "kpi_relevance": bd.kpi_relevance,
                    "data_availability": bd.data_availability,
                    "path_simplicity": bd.path_simplicity,
                    "composite": bd.composite,
                },
            })

        def _path_to_dict(path: list[str], packed: Any, bd: Any) -> dict[str, Any]:
            edges = []
            for i in range(len(path) - 1):
                edge_attrs = G.edges.get((path[i], path[i + 1]), {})
                edges.append({
                    "source": path[i],
                    "target": path[i + 1],
                    "relation": edge_attrs.get("type", "CAUSES"),
                    "confidence": edge_attrs.get("confidence", 0.5),
                    "ate_estimate": edge_attrs.get("ate_estimate"),
                    "lag_days_min": edge_attrs.get("lag_days_min"),
                    "lag_days_max": edge_attrs.get("lag_days_max"),
                    "is_validated": bool(edge_attrs.get("is_validated", False)),
                })
            return {
                "path_id": packed.path_id,
                "nodes": path,
                "edges": edges,
                "hops": len(path) - 1,
                "score": bd.composite,
                "score_breakdown": {
                    "entity_match": bd.entity_match,
                    "causal_confidence": bd.causal_confidence,
                    "data_recency": bd.data_recency,
                    "kpi_relevance": bd.kpi_relevance,
                    "data_availability": bd.data_availability,
                    "path_simplicity": bd.path_simplicity,
                },
                "candidate_treatments": packed.candidate_treatments,
                "candidate_confounders": packed.candidate_confounders,
                "recommended_causal_methods": packed.recommended_causal_methods,
            }

        top = [rc["root_cause"] for rc in ranked_root_causes[:3]]
        summary = (
            f"Root cause analysis for {kpi.replace('_', ' ')} identified "
            f"{len(refined)} contributing drivers. "
            f"Top drivers: {', '.join(t.replace('_', ' ') for t in top)}."
        )

        return {
            "target_kpi": kpi,
            "query": query,
            "rca_summary": summary,
            "ranked_root_causes": ranked_root_causes,
            "overall_confidence": _robustness_weighted_confidence(refined),
            "resolved_context": {
                "intent": resolved.intent,
                "target_kpi": kpi,
                "sku_id": business_context.get("sku_id") or None,
                "dc_id": business_context.get("dc_id") or None,
                "time_window": time_window,
                "confidence": resolved.confidence_scores.kpi if resolved.confidence_scores and resolved.confidence_scores.kpi else 0.8,
            },
            "candidate_paths": [_path_to_dict(p, pk, bd) for p, pk, bd in path_pairs],
            "path_depth_analyses": path_depth_analyses,
            "lifecycle": lifecycle,
        }

    @router.post("/rca/predict", tags=["rca"])
    async def post_rca_predict(
        request: Request,
        _user: TokenData = Depends(require_analyst),
    ) -> dict[str, Any]:
        """Predictive ("future-dates") RCA — a projection layer over existing
        causal ATE priors, entirely separate from post_rca_query above. See
        rca_agent/predictive_rca.py for the full explanation of why this is
        not a new causal estimator."""
        from rca_agent.predictive_rca import run_predictive_rca

        body = await request.json()
        query: str = body.get("query", "")
        if not query:
            raise HTTPException(status_code=422, detail="query is required")

        return await run_predictive_rca(query, _get_graph(), _get_neo4j_client())

    # ── Settings / LLM health ──────────────────────────────────────────────────

    @router.get("/settings/llm-health", tags=["settings"])
    async def llm_health(
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        import time
        provider = settings.llm_provider
        has_key = bool(
            settings.openai_api_key if provider == "openai" else settings.anthropic_api_key
        )
        model = settings.openai_model if provider == "openai" else settings.anthropic_model
        latency_ms = 0
        status = "ok" if has_key else "error"
        error = None if has_key else "API key not configured"
        if has_key:
            try:
                t0 = time.monotonic()
                from llm_service.llm_factory import get_llm_client
                client = get_llm_client(settings)
                await client.complete("You are a health check assistant.", "ping")
                latency_ms = round((time.monotonic() - t0) * 1000)
            except Exception as exc:  # noqa: BLE001
                status = "error"
                error = str(exc)
        return {
            "provider": provider,
            "model": model,
            "status": status,
            "latency_ms": latency_ms,
            "error": error,
        }

    @router.get("/settings/ontology-info", tags=["settings"])
    async def ontology_info(
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        import datetime
        G = _get_graph()
        return {
            "version": settings.ontology_version,
            "node_count": G.number_of_nodes(),
            "edge_count": G.number_of_edges(),
            "last_updated": datetime.date.today().isoformat(),
        }

    return router


# ── Module-level app instance (for uvicorn / Docker) ──────────────────────────
app = create_app()
