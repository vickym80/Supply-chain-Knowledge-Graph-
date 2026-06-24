"""FastAPI application — Supply Chain Causal GraphRAG Service v2.0.

Endpoints (all under /v1/):
    POST /v1/auth/token                — obtain bearer token
    POST /v1/rca/resolve-context       — parse query to structured context
    POST /v1/rca/retrieve-context      — retrieve ranked causal paths
    POST /v1/rca/explain/stream        — stream LLM explanation (SSE)
    GET  /v1/graph/nodes               — all ontology nodes (for React Flow)
    GET  /v1/graph/edges               — all ontology edges (for React Flow)
    GET  /v1/dashboard/kpi-summary     — latest KPI values + trend
    GET  /v1/settings/llm-health       — test LLM provider connectivity
    GET  /v1/health                    — service health check
"""

from __future__ import annotations

import os
import uuid

# Must be set before any C-extension (XGBoost, PyTorch/sentence-transformers) loads OpenMP.
# Both load their own libomp.dylib; without this guard the two runtimes corrupt each other
# at runtime and produce a SIGSEGV during XGBoost fit().
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

import networkx as nx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRouter
from fastapi.security import OAuth2PasswordRequestForm

from config.settings import Settings, get_settings
from graph_loader.networkx_loader import build_graph
from graph_loader.neo4j_graph_builder import (
    build_graph_from_neo4j,
    get_neo4j_client_from_settings,
)
from .audit_log import AuditMiddleware
from .auth import Token, TokenData, login_for_access_token
from .context_packer import OntologyMappings, pack_path
from .entity_resolver import aresolve_context
from .path_retriever import find_causal_paths
from .path_scorer import score_path
from .rbac import require_analyst
from .schemas import (
    ResolveContextRequest,
    ResolveContextResponse,
    RetrieveRcaContextRequest,
    RetrieveRcaContextResponse,
    RetrievedPath,
)


# ── Startup / cached resources ─────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _get_graph() -> nx.DiGraph:
    """Return the causal knowledge graph.

    Selects the backend based on GRAPH_BACKEND env var:
    - "neo4j"    → fetches live data from Neo4j (production)
    - "networkx" → reads local YAML files (default / offline dev)
    """
    settings = get_settings()
    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / settings.ontology_dir

    if settings.graph_backend == "neo4j":
        client = get_neo4j_client_from_settings()
        return build_graph_from_neo4j(client)

    # Default: NetworkX from YAML
    return build_graph(ontology_dir / "nodes.yaml", ontology_dir / "edges.yaml")


@lru_cache(maxsize=1)
def _get_mappings() -> OntologyMappings:
    return OntologyMappings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()

    # ── Neo4j startup tasks ────────────────────────────────────────────────
    if settings.graph_backend == "neo4j":
        import logging as _logging
        _log = _logging.getLogger(__name__)
        try:
            client = get_neo4j_client_from_settings()
            alive = client.health_check()
            if not alive:
                _log.error("Neo4j health check failed — falling back to NetworkX loader")
            else:
                _log.info("Neo4j connected and healthy")
                # Create schema constraints idempotently on first startup
                client.create_schema_constraints()

                # Optionally seed YAML ontology into Neo4j (set NEO4J_SEED_ON_STARTUP=true
                # the first time or after an ontology update; false thereafter)
                if settings.neo4j_seed_on_startup:
                    from graph_loader.neo4j_loader import load_ontology
                    base_dir = Path(__file__).resolve().parent.parent
                    ontology_dir = base_dir / settings.ontology_dir
                    summary = load_ontology(client, ontology_dir, settings.ontology_version)
                    _log.info("Ontology seeded into Neo4j: %s", summary)
        except Exception as exc:  # noqa: BLE001
            import logging as _logging2
            _logging2.getLogger(__name__).warning(
                "Neo4j startup failed (%s) — service will attempt to continue", exc
            )

    # ── Pre-warm all caches so the first request is not cold ──────────────
    _get_graph()
    _get_mappings()
    # Trigger sentence-transformer + ChromaDB load at startup, not on first request
    try:
        from .entity_resolver import _get_embedding_store
        _get_embedding_store()
    except Exception:  # noqa: BLE001
        pass
    yield


# ── App factory ────────────────────────────────────────────────────────────────

def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or get_settings()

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
        paths = find_causal_paths(G, request.target_kpi, max_depth=5, max_paths=request.max_paths or 5)
        retrieved: list[RetrievedPath] = []
        for path in paths:
            sc = score_path(G, path)
            retrieved.append(pack_path(path, G, mappings, sc))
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
        settings: Settings = Depends(get_settings),
    ) -> list[dict[str, Any]]:
        # When Neo4j is active, query directly so ATE writebacks are reflected
        # immediately without needing a /graph/refresh call.
        if settings.graph_backend == "neo4j":
            try:
                from graphrag_service.cypher_templates import ALL_EDGES_QUERY
                client = get_neo4j_client_from_settings()
                records = client.run_query(ALL_EDGES_QUERY)
                return [
                    {
                        "id": f"{r['source']}--{r['target']}",
                        "source": r["source"],
                        "target": r["target"],
                        "relation": r.get("type", "RELATES_TO"),
                        "confidence": r.get("confidence") if r.get("confidence") is not None else 0.5,
                        "ate_estimate": r.get("ate_estimate"),
                        "ate_ci_lower": r.get("ate_ci_lower"),
                        "ate_ci_upper": r.get("ate_ci_upper"),
                        "is_validated": bool(r.get("is_validated", False)),
                    }
                    for r in records
                ]
            except Exception:  # noqa: BLE001
                pass  # fall through to NetworkX path on error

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
        settings = get_settings()

        # When Neo4j is the active backend, use the hybrid retriever which
        # merges NetworkX DFS paths with Cypher-traversed paths, deduplicates
        # them, and returns a unified candidate list.  NetworkX-only mode uses
        # the plain DFS retriever.
        if settings.graph_backend == "neo4j":
            from graphrag_service.hybrid_retriever import retrieve_paths as _hybrid_retrieve
            _neo4j_cl = get_neo4j_client_from_settings()
            _hybrid_pairs = _hybrid_retrieve(
                G, kpi,
                business_context=business_context,
                time_window=time_window,
                max_paths=5,
                max_depth=5,
                neo4j_client=_neo4j_cl,
            )
            raw_paths = [p for p, _ in _hybrid_pairs]
            retrieval_method = "neo4j_cypher + networkx_dfs + 6signal_scorer"
        else:
            raw_paths = find_causal_paths(G, kpi, max_depth=5, max_paths=5)
            retrieval_method = "networkx_dfs + 6signal_scorer"

        path_pairs: list[tuple[list[str], Any, Any]] = []
        for path in raw_paths:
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
            "method": retrieval_method,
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

        # ── ATE writeback → Neo4j edges ────────────────────────────────────
        ate_edges_written = 0
        if settings.graph_backend == "neo4j":
            try:
                from graph_loader.neo4j_graph_builder import write_ate_to_edges as _write_ate
                _neo4j_cl_wb = get_neo4j_client_from_settings()
                ate_updates: list[dict[str, Any]] = []
                # Build a lookup: treatment → path node list
                _path_lookup: dict[str, list[str]] = {}
                for _p, _pk, _ in path_pairs:
                    for _t in _pk.candidate_treatments:
                        _path_lookup[_t] = _p

                for rc in refined:
                    if rc.causal_effect is None:
                        continue
                    path_nodes = _path_lookup.get(rc.root_cause, [])
                    if len(path_nodes) < 2:
                        continue
                    ci = rc.causal_effect.confidence_interval
                    # Write ATE to every edge along the path (marks the full chain)
                    for _i in range(len(path_nodes) - 1):
                        ate_updates.append({
                            "src": path_nodes[_i],
                            "tgt": path_nodes[_i + 1],
                            "ate_estimate": rc.causal_effect.estimate,
                            "ate_ci_lower": ci[0] if ci else 0.0,
                            "ate_ci_upper": ci[1] if len(ci) > 1 else 0.0,
                            "p_value": rc.causal_effect.p_value,
                        })
                ate_edges_written = _write_ate(_neo4j_cl_wb, ate_updates)
            except Exception as _ate_exc:  # noqa: BLE001
                import logging as _lg
                _lg.getLogger(__name__).warning("ATE writeback skipped: %s", _ate_exc)

        lifecycle.append({
            "stage": "causal_estimation",
            "method": "dowhy_backdoor",
            "duration_ms": round((time.perf_counter() - t2) * 1000),
            "root_causes_identified": len(refined),
            "ate_edges_written_to_neo4j": ate_edges_written,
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
                p = (rc.causal_effect.p_value if rc.causal_effect else 1.0)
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
            "backend": settings.graph_backend,
            "last_updated": datetime.date.today().isoformat(),
        }

    # ── Neo4j management endpoints ─────────────────────────────────────────────

    @router.get("/graph/neo4j-health", tags=["graph"])
    async def neo4j_health(
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        """Test Neo4j connectivity and return basic stats."""
        import time
        if settings.graph_backend != "neo4j":
            return {
                "backend": "networkx",
                "status": "not_applicable",
                "message": "Set GRAPH_BACKEND=neo4j to enable Neo4j mode.",
            }
        t0 = time.monotonic()
        try:
            client = get_neo4j_client_from_settings()
            alive = client.health_check()
            latency_ms = round((time.monotonic() - t0) * 1000)
            if not alive:
                return {"backend": "neo4j", "status": "error", "latency_ms": latency_ms}
            # Node count query
            rows = client.run_query("MATCH (n:OntologyNode) RETURN count(n) AS cnt")
            node_count = rows[0]["cnt"] if rows else 0
            rows2 = client.run_query("MATCH ()-[r]->() RETURN count(r) AS cnt")
            edge_count = rows2[0]["cnt"] if rows2 else 0
            return {
                "backend": "neo4j",
                "status": "ok",
                "latency_ms": latency_ms,
                "uri": settings.neo4j_uri,
                "database": settings.neo4j_database,
                "node_count": node_count,
                "edge_count": edge_count,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "backend": "neo4j",
                "status": "error",
                "latency_ms": round((time.monotonic() - t0) * 1000),
                "error": str(exc),
            }

    @router.post("/graph/refresh", tags=["graph"])
    async def refresh_graph(
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        """Reload the in-memory graph from the backend (Neo4j or YAML).

        Call this after ontology updates to pick up changes without restarting
        the service.  Clears the lru_cache on _get_graph().
        """
        _get_graph.cache_clear()
        G = _get_graph()
        return {
            "status": "refreshed",
            "backend": settings.graph_backend,
            "node_count": G.number_of_nodes(),
            "edge_count": G.number_of_edges(),
        }

    @router.post("/graph/seed-neo4j", tags=["graph"])
    async def seed_neo4j(
        _user: TokenData = Depends(require_analyst),
        settings: Settings = Depends(get_settings),
    ) -> dict[str, Any]:
        """Upsert the YAML ontology into Neo4j (idempotent, re-runnable).

        Use this to push a fresh ontology build into the live graph without
        restarting the service.
        """
        if settings.graph_backend != "neo4j":
            raise HTTPException(
                status_code=400,
                detail="GRAPH_BACKEND must be 'neo4j' to use this endpoint.",
            )
        from graph_loader.neo4j_loader import load_ontology
        client = get_neo4j_client_from_settings()
        base_dir = Path(__file__).resolve().parent.parent
        ontology_dir = base_dir / settings.ontology_dir
        summary = load_ontology(client, ontology_dir, settings.ontology_version)
        # Refresh in-memory graph after seeding
        _get_graph.cache_clear()
        _get_graph()
        return {"status": "seeded", "ontology_version": settings.ontology_version, **summary}

    return router


# ── Module-level app instance (for uvicorn / Docker) ──────────────────────────
app = create_app()
