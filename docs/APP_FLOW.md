# Supply Chain Causal GraphRAG — Application Flow

> **Version**: 2.0.0 | **Stack**: FastAPI (Python 3.12) + Next.js 14 + NetworkX + DoWhy

---

## Overview

The application answers a single class of question: **"Why did a supply chain KPI degrade, and what should we do about it?"**

A user types a natural language query. The system resolves entities, traverses a causal knowledge graph, estimates treatment effects with DoWhy, ranks interventions, and streams an LLM explanation — all in under 6 seconds.

---

## System Architecture

```
Browser (Next.js 14, port 9002)
    │
    │  /api/v1/* proxy rewrites → http://localhost:9050
    ▼
FastAPI Backend (port 9050)
    │
    ├── Entity Resolver    (sentence-transformers + OpenAI/Claude LLM)
    ├── Knowledge Graph    (NetworkX DiGraph, loaded from ontology/nodes+edges YAML)
    ├── Path Retriever     (DFS, terminal-only)
    ├── Path Scorer        (6-signal composite)
    ├── Context Packer     (ontology-driven feature/intervention mappings)
    ├── Causal Estimator   (DoWhy backdoor.linear_regression)
    ├── Baseline RCA       (XGBoost + SHAP feature importance)
    └── Recommendation Ranker (multi-signal: impact × feasibility × lead time)
```

---

## End-to-End Request Flow

### Step 0 — Service Startup

When `./start_backend.sh` runs:

1. FastAPI `lifespan()` hook fires before any request is accepted.
2. `_get_graph()` loads `ontology/nodes.yaml` + `ontology/edges.yaml` into a NetworkX `DiGraph` and caches it.
3. `_get_mappings()` loads `feature_mapping.yaml` and `intervention_mapping.yaml` into `OntologyMappings`.
4. `_get_embedding_store()` cold-loads `sentence-transformers/all-mpnet-base-v2` and populates ChromaDB with all ontology node embeddings. This takes ~12s once; subsequent requests hit the `@lru_cache`.

---

### Step 1 — User Types a Query

**UI**: `ui/src/app/rca/page.tsx` → `QueryInput.tsx`

The user types, for example:
```
Why did stockout rate increase for SKU_1001 at DC_EAST over the last 7 days?
```

`runRCA(query)` in `ui/src/lib/api-client.ts` sends:

```http
POST /api/v1/rca/query
Content-Type: application/json
Authorization: Bearer <JWT>

{ "query": "Why did stockout rate increase for SKU_1001 at DC_EAST over the last 7 days?" }
```

The Next.js config rewrites `/api/v1/*` → `http://localhost:9050/v1/*`.

---

### Step 2 — Stage 1: Entity Resolution

**Backend**: `graphrag_service/entity_resolver.py` → `aresolve_context(query)`

Three-stage pipeline:

| Stage | Trigger | Method |
|---|---|---|
| 1 | Always | Embed query → ChromaDB top-10 cosine similarity → return if confidence ≥ 0.85 |
| 2 | Stage 1 confidence < 0.85 | Pass top-3 candidates + query context to LLM (OpenAI/Claude) for disambiguation |
| 3 | Stage 2 unavailable | `re.search(r"sku[_-]?[0-9a-zA-Z]+")` regex fallback |

**Output** (`ResolveContextResponse`):
```json
{
  "intent": "causal_rca",
  "target_kpi": "stockout_rate",
  "resolved_entities": {
    "sku_id": "SKU_1001",
    "dc_id": "DC_EAST"
  },
  "time_window": "last_7_days",
  "confidence_scores": { "kpi": 0.94, "sku": 0.91, "dc": 0.88 }
}
```

---

### Step 3 — Stage 2+3: Path Retrieval and 6-Signal Scoring

**Backend**: `graphrag_service/path_retriever.py` → `find_causal_paths(G, "stockout_rate")`

The DFS traverses the graph **in reverse** (from effect to cause), following edges whose `type` is in `{"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}`. Only terminal paths are emitted (paths where the current node has no further valid upstream predecessors, or depth ≥ 5).

**Example paths returned for `stockout_rate`:**

| # | Path | Hops |
|---|---|---|
| 1 | `component_shortage → supplier_lead_time_delay → inbound_delay → low_dc_inventory → low_inventory_cover → stockout_rate` | 5 |
| 2 | `port_congestion → inbound_delay → low_dc_inventory → low_inventory_cover → stockout_rate` | 4 |
| 3 | `supplier_lead_time_delay → inbound_delay → low_dc_inventory → stockout_rate` | 3 |
| 4 | `promotion_execution_failure → forecast_error → inventory_depletion → stockout_rate` | 3 |
| 5 | `demand_spike → inventory_depletion → low_inventory_cover → stockout_rate` | 3 |

Each path is then scored by `score_path_with_breakdown()`:

```
composite = 0.30 × entity_match
          + 0.25 × causal_confidence  (geometric mean of edge confidences)
          + 0.15 × data_recency       (validated edges + lag vs time window)
          + 0.15 × kpi_relevance      (applicable_kpis edge metadata)
          + 0.10 × data_availability  (required features mapped to gold tables)
          + 0.05 × path_simplicity    (1/log(len+1))
```

---

### Step 4 — Context Packing

**Backend**: `graphrag_service/context_packer.py` → `pack_path()`

For each scored path, `OntologyMappings` resolves:
- **`candidate_treatments`**: features observable for the root cause node (e.g., `supplier_lead_time_delay` → `["supplier_lead_time_days"]`)
- **`candidate_confounders`**: upstream siblings of the root cause not on the main path; falls back to `["demand_units", "promotion_flag", ...]` if none
- **`required_features`**: union of features across all driver/mediator nodes
- **`gold_tables`**: Delta table names from `feature_mapping.yaml`
- **`recommended_causal_methods`**: escalates with path length — `dowhy_backdoor_adjustment` for 1–2 hops; `+ econml_double_ml` at 3; `+ pywhy_gcm` at 4+

---

### Step 5 — Stage 4: Causal Estimation

**Backend**: `rca_agent/baseline_rca.py` and `rca_agent/causal_rca.py`

For each candidate path, the pipeline runs two estimators in sequence:

#### 5a. Baseline RCA (XGBoost + SHAP)

`run_baseline_rca(rca_input)` in `baseline_rca.py`:

1. `fetch_features()` in `databricks_client.py` returns synthetic deterministic feature data (30 rows, seeded by `sku_id + dc_id + feature_id`). In production this queries Databricks Delta tables.
2. `XGBRegressor(n_estimators=50, n_jobs=1)` fits treatment features → outcome column.
3. SHAP `TreeExplainer` extracts feature importances. If SHAP fails (XGBoost 2.x incompatibility), falls back to `model.feature_importances_`.
4. Produces `evidence_score = 0.6 × shap_score + 0.4 × delta_score`.

#### 5b. Causal RCA (DoWhy ATE)

`run_causal_rca(rca_input, baseline)` in `causal_rca.py` → `dowhy_estimator.py`:

1. Builds a DOT-language DAG: `treatment → [mediators] → outcome`, plus confounder arrows, skipping any confounder already in the causal chain (prevents self-loops).
2. `dowhy.CausalModel` identifies the backdoor estimand.
3. `model.estimate_effect(method_name="backdoor.linear_regression")` computes ATE in pure numpy.
4. Manual OLS t-test computes p-value without spawning subprocesses.

**Output per root cause:**
```json
{
  "root_cause": "supplier_lead_time_days",
  "evidence_score": 0.710,
  "causal_path": "inbound_delay → low_dc_inventory → stockout_rate",
  "causal_effect": { "estimate": -0.0058, "p_value": 0.031, "confidence_interval": [-0.0064, -0.0052] },
  "recommended_actions": ["expedite_po", "activate_alternate_supplier"]
}
```

---

### Step 6 — Stage 5: Recommendation Ranking

**Backend**: `recommendation_agent/recommendation_ranker.py` → `rank_interventions_with_context()`

Each intervention is scored on 4 signals:

| Signal | Weight | Meaning |
|---|---|---|
| Causal evidence | 0.40 | ATE magnitude × evidence score of the root cause |
| Feasibility | 0.25 | No approval required: +0.2 bonus; owner availability |
| Impact | 0.20 | Estimated unit impact on KPI |
| Lead time | 0.15 | `expedite_po` (2d) > `rebalance_inventory` (5d) > `increase_safety_stock` (14d) |

Interventions are returned ordered by `composite_score` descending, with `approval_required`, `action_owner`, `estimated_impact_days`, and a human-readable `rationale`.

---

### Step 7 — Response Assembly

`POST /v1/rca/query` returns a single JSON response:

```json
{
  "target_kpi": "stockout_rate",
  "query": "Why did stockout rate increase...",
  "rca_summary": "Root cause analysis for stockout rate identified 5 contributing drivers. Top drivers: supplier lead time days, inbound delay hours, promotion flag.",
  "overall_confidence": 0.683,
  "ranked_root_causes": [ ... ],
  "candidate_paths": [ ... ],
  "path_depth_analyses": [ ... ],
  "resolved_context": {
    "intent": "causal_rca",
    "target_kpi": "stockout_rate",
    "sku_id": "SKU_1001",
    "dc_id": "DC_EAST",
    "time_window": "last_7_days",
    "confidence": 0.94
  },
  "lifecycle": [
    { "stage": "entity_resolution", "duration_ms": 3490, "method": "embedding+llm" },
    { "stage": "path_retrieval_and_scoring", "duration_ms": 12 },
    { "stage": "causal_estimation", "duration_ms": 1280, "root_causes_identified": 5 },
    { "stage": "recommendation_ranking", "duration_ms": 4 },
    { "stage": "llm_explanation", "streaming": true }
  ]
}
```

---

### Step 8 — LLM Explanation Stream

**Backend**: `POST /v1/rca/explain/stream`
**Frontend**: `ExplanationStream.tsx` using `useLLMStream` hook

After the RCA response renders, the UI fires a second request to stream an explanation:

```http
POST /api/v1/rca/explain/stream
{ "query": "...", "rca_summary": "...", "ranked_root_causes": [...] }
```

The backend calls `llm_service.llm_factory.get_llm_client(settings)` which routes to either:
- **OpenAI** (`openai_client.py`) — `gpt-4o` with `stream=True`
- **Claude** (`claude_client.py`) — `claude-sonnet-4-6` with streaming SSE

Tokens stream back as Server-Sent Events:
```
data: Supplier lead time  
data: increased by 12 days,  
data: which caused inbound shipments to DC_EAST  
data: to arrive 48 hours late...
data: [DONE]
```

---

## UI Screen Transitions

```
/dashboard
  └── KPI cards (Stockout Rate, Fill Rate, OTIF, Days of Supply)
  └── Anomaly alert banner → [Investigate →] button
        ↓
/rca
  ├── QueryInput    (natural language box)
  ├── ResolvedContext panel (intent chip, KPI badge, entity pills, time window)
  ├── CausalPathList (ranked paths as interactive node chains)
  ├── EvidencePanel  (ATE, CI bars, evidence scores)
  ├── InterventionList (ranked actions with impact/feasibility chips)
  └── ExplanationStream (streaming LLM narrative with citation highlights)
        ↓
/graph
  └── React Flow canvas (all ontology nodes, dagre layout)
  └── NodeDetailDrawer (click any node)
        ↓
/settings
  ├── LLMProviderToggle (OpenAI ↔ Claude, live health check)
  ├── APIKeyForm
  └── OntologyVersionBadge
```

---

## API Endpoint Summary

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/v1/auth/token` | None | Obtain JWT (pbkdf2_sha256 hashed) |
| GET | `/v1/health` | None | Service health check |
| POST | `/v1/rca/resolve-context` | Bearer | Parse query → structured entities |
| POST | `/v1/rca/retrieve-context` | Bearer | Retrieve ranked causal paths |
| POST | `/v1/rca/query` | Bearer | Full pipeline: resolve → retrieve → estimate → rank |
| POST | `/v1/rca/explain/stream` | Bearer | SSE streaming LLM explanation |
| GET | `/v1/graph/nodes` | Bearer | All ontology nodes (React Flow) |
| GET | `/v1/graph/edges` | Bearer | All ontology edges (React Flow) |
| GET | `/v1/dashboard/kpi-summary` | Bearer | KPI values + trend + anomalies |
| GET | `/v1/settings/llm-health` | Bearer | LLM provider connectivity check |
| GET | `/v1/settings/ontology-info` | Bearer | Ontology version + node/edge counts |

---

## Typical Latency Budget (single RCA query)

| Stage | Time |
|---|---|
| Entity resolution (embedding warm) | ~3.5s (LLM disambiguation call) |
| Path retrieval + DFS (5 paths) | ~12ms |
| 6-signal scoring + context packing | ~8ms |
| Causal estimation (5 paths, DoWhy) | ~1.3s |
| Recommendation ranking | ~4ms |
| **Total (cold LLM call)** | **~5.2s** |
| First token of streaming explanation | ~1.0s after RCA completes |

---

## Running the Application

```bash
# Terminal 1 — Backend
./start_backend.sh
# → http://localhost:9050
# → http://localhost:9050/docs  (Swagger UI)

# Terminal 2 — Frontend
./start_ui.sh
# → http://localhost:9002
```

**Environment variables required** (`.env`):
```
OPENAI_API_KEY=sk-...
# or
ANTHROPIC_API_KEY=sk-ant-...
LLM_PROVIDER=openai   # or "claude"
SECRET_KEY=<random 32-byte hex>
```
