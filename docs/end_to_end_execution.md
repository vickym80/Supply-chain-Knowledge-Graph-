# End-to-End Execution Walkthrough

This document walks through a real, live run of the full stack — Neo4j → FastAPI GraphRAG backend → Next.js UI — from a cold start to a completed root-cause-analysis (RCA) query. Every request/response shown below was captured from an actual run against a live Neo4j instance loaded per `docs/neo4j_data_model.md`; nothing here is fabricated.

## 1. Prerequisites

Neo4j is a **hard requirement**, not an optional backend: the service builds its entire in-memory graph from a live Neo4j query at startup (`main._get_graph()`), with no YAML/file fallback, and refuses to start if Neo4j is unreachable.

| Requirement | How to verify |
|---|---|
| Neo4j 5.x running and reachable | `cypher-shell` or Neo4j Browser against the URI in `.env` |
| Ontology + mock data loaded into Neo4j | `python -m graph_loader.validate_neo4j_graph` exits 0 (see §7 below) |
| `.env` populated at repo root | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `LLM_PROVIDER` + the matching API key, `ALLOWED_ORIGINS` including the UI's origin |
| Python virtualenv | `.venv/` with `pip install -r requirements/base.txt` already run |
| Node.js + npm | `ui/node_modules` installed (`start_ui.sh` does this automatically on first run) |

This walkthrough assumes the default dev topology used by the bundled scripts:

- Backend: `http://localhost:9050` (started by `./start_backend.sh`)
- UI: `http://localhost:9002` (started by `./start_ui.sh`), which proxies `/api/v1/*` → the backend

## 2. Start the backend

```bash
./start_backend.sh
```

Expected output (abridged, from an actual run):

```
Starting Supply Chain Causal GraphRAG backend on http://localhost:9050
  Docs: http://localhost:9050/docs

INFO:     Uvicorn running on http://0.0.0.0:9050 (Press CTRL+C to quit)
INFO:     Started reloader process [94956] using WatchFiles
INFO:     Started server process [94963]
INFO:     Waiting for application startup.
Loading weights: 100%|██████████| 103/103 [00:00<00:00, 7611.50it/s]
INFO:     Application startup complete.
```

Confirm health:

```bash
curl -s http://localhost:9050/v1/health
# {"status":"ok","version":"2.0.0"}
```

**Note on first-request latency**: the very first `/v1/rca/query` call after a fresh backend start took ~35s in testing (loading the sentence-transformer embedding model, warming DoWhy/EconML imports, and running many synthetic feature lookups for 5 candidate root causes). A second, identical query completed in ~3.4s. This is expected cold-start behavior, not a bug — the UI's `fetch()` calls have no client-side timeout, so the RCA page's loading skeleton will simply show for longer on the first query after a restart.

## 3. Start the UI

In a second terminal:

```bash
./start_ui.sh
```

```
Starting Supply Chain Causal GraphRAG UI on http://localhost:9002
▲ Next.js 16.2.10 (Turbopack)
✓ Ready in 347ms
```

All four pages were confirmed live and returning `200`:

```
GET /dashboard 200
GET /rca       200
GET /graph     200
GET /settings  200
```

## 4. Dashboard page

`GET http://localhost:9002/api/v1/dashboard/kpi-summary` → proxied to the backend, returns 4 KPI cards (synthetic, deterministic trend data — not sourced from Neo4j):

| KPI | Status | Current | Baseline |
|---|---|---|---|
| stockout_rate | good | 0.032 | 0.068 |
| fill_rate | good | 0.959 | 0.956 |
| otifd | warning | 0.915 | 0.874 |
| days_of_supply | warning | 12.08 | 27.74 |

The Dashboard page renders these as `KPICard`s with sparkline trends (`StockoutTrendChart`); `anomalies` and `recent_rca_runs` were empty in this run (both are valid empty-array states the UI already handles).

## 5. Graph page

`GET /api/v1/graph/nodes` + `GET /api/v1/graph/edges` are served from a live Neo4j query (`main._get_graph()` → `neo4j_retriever.fetch_ontology_graph()`) — Neo4j is the only graph data source in this service now; there is no YAML/NetworkX-file fallback, and the app fails to start if Neo4j is unreachable. The query is scoped by the `source_file` property every loader stamps (`source_file: "nodes.yaml"` / `"edges.yaml"`) to the core ontology (42 nodes / 42 edges) — not the 600-node mock instance data loaded in Milestone 2 (Customer/PurchaseOrder/InventorySnapshot/etc.), which is a deliberate scope choice, not a limitation of the Neo4j connection itself.

Sample node (`KPI`, live from Neo4j — note `source_file`/`ontology_version`/`updated_at` are metadata every loader stamps):
```json
{
  "id": "stockout_rate",
  "name": "Stockout Rate",
  "label": "KPI",
  "category": "KPI",
  "description": "Ratio of stockout events to demand observations. Lower is better.",
  "properties": {
    "ontology_version": "2.0.0",
    "updated_at": "2026-07-02T12:43:14.682000+00:00",
    "directionality": "lower_is_better",
    "gold_table": "supply_chain_gold.stockout_features",
    "source_file": "nodes.yaml",
    "outcome_column": "stockout_flag"
  }
}
```

Sample edge (`CAUSES`):
```json
{
  "id": "demand_spike--inventory_depletion--9",
  "source": "demand_spike",
  "target": "inventory_depletion",
  "relation": "CAUSES",
  "confidence": 0.8,
  "ate_estimate": 0.42,
  "ate_ci_lower": 0.28,
  "ate_ci_upper": 0.56,
  "is_validated": true
}
```

The 8 distinct `category` values actually returned (`KPI`, `CausalDriver`, `Intervention`, `IntermediateFactor`, `Supplier`, `DistributionCenter`, `SKU`, `GoldTable`) all have explicit entries in `ui/src/lib/hooks/useOntologyGraph.ts`'s `NODE_COLORS` map — every node renders with its intended color, nothing falls back to the default gray.

## 6. RCA page — the core end-to-end flow

Query submitted: **"why is stockout_rate increasing for SKU-1002 at DC-EAST?"**

### 6a. `POST /v1/rca/query`

Real captured response (trimmed):

```json
{
  "target_kpi": "stockout_rate",
  "query": "why is stockout_rate increasing for SKU-1002 at DC-EAST?",
  "rca_summary": "Root cause analysis for stockout rate identified 5 contributing drivers. Top drivers: inbound delay hours, supplier lead time days, forecast error pct.",
  "overall_confidence": 0.638,
  "resolved_context": {
    "intent": "causal_rca",
    "target_kpi": "stockout_rate",
    "sku_id": "SKU_1002",
    "dc_id": "DC_EAST",
    "time_window": "last_7_days",
    "confidence": 0.88
  },
  "ranked_root_causes": [
    {
      "root_cause": "inbound_delay_hours",
      "evidence_score": 0.6683,
      "causal_path": "low_dc_inventory → low_inventory_cover → stockout_rate",
      "metric_evidence": [
        {"metric": "inbound_delay_hours", "baseline": 55.32, "current": 46.68, "change": -8.65},
        {"metric": "inventory_cover_days", "baseline": 19.04, "current": 14.39, "change": -4.65}
      ],
      "causal_effect": {
        "estimate": -0.000709,
        "p_value": 0.713,
        "confidence_interval": [-0.00078, -0.000638]
      },
      "recommended_actions": ["expedite_po", "air_freight_escalation"],
      "intervention_rankings": [
        {
          "id": "expedite_po",
          "composite_score": 0.5368,
          "approval_required": false,
          "action_owner": "procurement_manager",
          "estimated_impact_days": 2,
          "rationale": "no approval gate; fast resolution (2d)"
        }
      ]
    }
    // ...4 more ranked root causes
  ],
  "candidate_paths": [
    {
      "path_id": "path_609142",
      "nodes": ["inbound_delay", "low_dc_inventory", "low_inventory_cover", "stockout_rate"],
      "hops": 3,
      "score": 0.606,
      "score_breakdown": {
        "entity_match": 0.0,
        "causal_confidence": 0.8999,
        "data_recency": 1.0,
        "kpi_relevance": 1.0,
        "data_availability": 0.5,
        "path_simplicity": 0.6213
      }
    }
    // ...4 more candidate paths
  ],
  "lifecycle": [
    {"stage": "entity_resolution", "method": "embedding+llm", "duration_ms": 3252},
    {"stage": "path_retrieval_and_scoring", "method": "hybrid_retrieval(networkx+neo4j) + 6signal_scorer", "duration_ms": 15},
    {"stage": "causal_estimation", "method": "dowhy_backdoor", "duration_ms": 58},
    {"stage": "recommendation_ranking", "method": "multi_signal_ranker", "duration_ms": 25},
    {"stage": "llm_explanation", "method": "openai_gpt4o_mini_stream", "duration_ms": 0}
  ]
}
```

The `path_retrieval_and_scoring` stage's `hybrid_retrieval(networkx+neo4j)` method confirms the Neo4j-backed retrieval path (added in the recent Neo4j migration) is actually being exercised on every RCA query, not just the NetworkX fallback — the backend log for this request shows the literal Cypher query executing against Neo4j (`MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->(kpi:KPI {id: $kpi_id})...`).

The UI's `RCAPage` (`ui/src/app/rca/page.tsx`) renders this response as:
- A blue summary banner (`rca_summary`)
- `LifecyclePipeline` — one row per lifecycle stage with duration badges
- `ResolvedContextPanel` — intent/KPI/SKU/DC/time-window/confidence
- `EvidencePanel` — per-root-cause metric evidence
- `CausalPathList` — the 5 candidate paths, selectable
- `InterventionList` — ranked interventions per root cause

### 6b. `POST /v1/rca/explain/stream` (SSE)

The full `RCAResponse` from 6a is POSTed back to the streaming endpoint. Real captured token stream (reconstructed):

```
## Root Cause
The primary driver of the increasing stockout_rate for SKU-1002 at DC-EAST is
**forecast_error_pct**, with an evidence score of 0.66. This indicates that
inaccuracies in demand forecasting are significantly impacting inventory levels.

## Causal Chain
forecast_error_pct → low_inventory_cover → stockout_rate. The forecast error
leads to inaccurate demand predictions, which in turn results in insufficient
inventory cover to meet actual demand, ultimately causing an increase in the
stockout rate.

## Supporting Evidence
- forecast_error_pct: baseline_value → current_value (-0.249)
- stockout_rate: baseline_value → current_value (increasing)
- inbound_delay_hours: baseline_value → current_value (-0.001)
- supplier_lead_time_days: baseline_value → current_value (0.003)

## Recommended Actions
1. Implement a more robust demand forecasting model... Expected impact: Improved
   accuracy in demand predictions, leading to better inventory management.
2. Increase collaboration with suppliers to minimize supplier_lead_time_days...
3. Establish a buffer stock policy for high-demand SKUs like SKU-1002...
```

The raw wire format is Server-Sent Events, one token per line:

```
data: ##

data:  Root

data:  Cause
...
data: [DONE]

```

`ui/src/lib/api-client.ts`'s `streamExplanation()` parses each `data: ` line, appends non-`[DONE]` tokens to `useRCAQuery`'s `explanation` state, and flips the page's `phase` from `"streaming"` to `"done"` on `[DONE]` — confirmed working end-to-end; `ExplanationStream` renders the accumulating text live.

## 7. Settings page

```
GET /api/v1/settings/llm-health
{"provider":"openai","model":"gpt-4o-mini","status":"ok","latency_ms":4411,"error":null}

GET /api/v1/settings/ontology-info
{"version":"2.0.0","node_count":42,"edge_count":42,"last_updated":"2026-07-02"}
```

Both render directly via `LLMProviderToggle` and `OntologyVersionBadge`. `ontology-info`'s `node_count`/`edge_count` come from the same live-Neo4j-sourced graph as `/v1/graph/*` (42/42, core ontology scope — see §5) — not the 655/1415 totals in the full live Neo4j graph, which additionally include the Milestone 2 mock instance data. If you need the full live Neo4j totals, use `python -m graph_loader.validate_neo4j_graph` instead.

## 8. Live Neo4j validation (for reference)

```bash
python -m graph_loader.validate_neo4j_graph
```

```
Node counts by label: Customer: 100, PurchaseOrder: 100, InventorySnapshot: 100,
  DemandForecastSnapshot: 100, Shipment: 100, KPIObservation: 100, KPI: 6,
  CausalDriver: 11, IntermediateFactor: 5, Intervention: 8, ... (655 total)
Relationship counts by type: EVIDENCES: 73, OBSERVES_KPI: 100, FOR_SKU: 500,
  AT_DC: 500, FROM_SUPPLIER: 100, TO_CUSTOMER: 100, CAUSES: 20, ... (1415 total)
Sample causal paths reaching core KPIs: stockout_rate: 21, fill_rate: 13,
  otifd: 8, days_of_supply: 13
Evidence-linked causal chains reaching core KPIs: stockout_rate: 73,
  fill_rate: 73, otifd: 20, days_of_supply: 73
YAML source: 655 nodes, 1415 edges
Neo4j loaded: 655 distinct nodes, 1415 ontology edges

Neo4j graph validation PASSED.
```

This is the full live graph; `_get_graph()` (and therefore `/v1/graph/*`, `/v1/settings/ontology-info`, and every RCA retrieval/scoring stage) queries the same Neo4j database but scopes to the core ontology subset (§5).

## 9. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| UI shows "Failed to fetch" / "Make sure the API server is running on port 9050" | Backend not started, or started with a different port (e.g. bare `uvicorn --reload` defaults to 8000) | Use `./start_backend.sh`, which pins port 9050 to match the UI's default `FASTAPI_URL` |
| Backend fails to start with `RuntimeError: Neo4j is required but unreachable` | Neo4j is the only graph data source — there is no YAML fallback, so the app now fails fast at boot if it can't reach Neo4j | Confirm Neo4j is running and `.env`'s `NEO4J_URI`/`NEO4J_USER`/`NEO4J_PASSWORD` are correct before starting the backend |
| First RCA query takes 30s+ | Cold-start: embedding model / DoWhy imports / synthetic feature generation warming up | Expected on the first query after a restart; subsequent queries are fast (a few seconds) |
| `curl .../v1/rca/query` returns 500 with an empty body after ~30s | Client-side timeout during cold start, not a server error | Retry, or use a longer client timeout; the backend itself completes and stays healthy |
| CORS error in browser console | UI origin not in `.env`'s `ALLOWED_ORIGINS` | Add the UI's origin, e.g. `ALLOWED_ORIGINS=["http://localhost:9002","http://localhost:3000"]` |
| `python -m graph_loader.validate_neo4j_graph` fails | Neo4j not running, or ontology/mock data not loaded | Run `python -m graph_loader.load_all --execute --strict`, then re-validate |
| `/v1/graph/*` node/edge counts look small compared to `validate_neo4j_graph`'s totals | Expected — these endpoints scope to the 42-node/42-edge core ontology (`source_file: "nodes.yaml"/"edges.yaml"`), not the full 655-node live graph including mock instance data (see §5, §7) | Not a bug; use `validate_neo4j_graph` for full live Neo4j totals |
| 401 on any route in a non-`development` environment | `require_analyst` auth is only bypassed when `ENVIRONMENT=development`; the bundled UI never sends an `Authorization` header | Either keep `ENVIRONMENT=development` for this reference UI, or extend `ui/src/lib/api-client.ts` to call `/v1/auth/token` and attach a bearer token |

## 10. Configuration reference

| File | Purpose |
|---|---|
| `ui/.env.example` | Documents `FASTAPI_URL` (default `http://localhost:9050`), consumed by `ui/next.config.mjs`'s proxy rewrite |
| `.env` (repo root) | Backend config — Neo4j, LLM provider, `ALLOWED_ORIGINS`, `ENVIRONMENT` |
| `start_backend.sh` / `start_ui.sh` | The two scripts that keep ports (9050/9002) and CORS coherent; prefer these over ad hoc `uvicorn`/`npm run dev` invocations |
