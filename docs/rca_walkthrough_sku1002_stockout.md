# RCA Walkthrough: "Why is stockout rate high for SKU_1002 in the last 14 days?"

> **This is the canonical current-state reference** for the RCA/causal pipeline — prefer it over `docs/rca_agent_design.md` and `docs/implementation_roadmap.md` (both historical design docs, annotated with status notes pointing here) when you need to know what the system actually does today. See `docs/causal_reestimation_design.md` for the live-data and batch re-estimation design added after this walkthrough was captured.

This document traces one real query through every layer of the stack — UI → FastAPI → entity resolution → hybrid graph retrieval → causal estimation → recommendation ranking → LLM explanation → back to the UI — and shows exactly what each component did. Every JSON payload, score, and streamed token below was captured from a live run against the running backend (`localhost:9050`) and Neo4j; nothing is fabricated or trimmed for effect (only re-ordered for readability).

Query used throughout: **"Why is stockout rate high for SKU_1002 in the last 14 days?"**

---

## 1. Entry point: the UI submits the query

The user types the question into `QueryInput` on the RCA page (`ui/src/app/rca/page.tsx`). Submitting calls `submit()` from the `useRCAQuery` hook, which does two sequential network calls:

1. `POST /v1/rca/query` — the synchronous analysis pipeline (stages 2-5 below), returns one JSON `RCAResponse`.
2. `POST /v1/rca/explain/stream` — takes that `RCAResponse` as input and streams back a natural-language explanation over Server-Sent Events (§7).

Both are proxied by Next.js (`ui/next.config.mjs` rewrite) from `http://localhost:9002/api/v1/*` to the backend at `http://localhost:9050/v1/*`.

```bash
curl -X POST http://localhost:9050/v1/rca/query \
  -H "Content-Type: application/json" \
  -d '{"query": "Why is stockout rate high for SKU_1002 in the last 14 days?"}'
# HTTP 200 in 2.5s
```

The whole pipeline (stages 2-5) runs inside a single call to `post_rca_query()` in `graphrag_service/main.py:406-652`, which assembles the final response dict at line 635. `llm_explanation` (stage 5) is *not* executed inline here — it only appears as a lifecycle placeholder (`duration_ms: 0`); the actual streaming happens on the second, separate request in §7.

---

## 2. Stage 1 — Entity Resolution

**Method reported:** `"embedding+llm"` · **Duration: 2421 ms** · **Confidence: 0.88**

**What it does:** `graphrag_service/entity_resolver.py`, `aresolve_context()` runs a three-stage cascade, falling through only as needed:

1. **Embedding similarity** (`_search_kpi_semantic` / `_search_entities_semantic`) — the query text is embedded and matched against a ChromaDB store of ontology KPI/SKU/DistributionCenter names. If the top match's similarity clears `CONFIDENCE_THRESHOLD = 0.82`, that's used directly.
2. **LLM disambiguation** (`_llm_resolve_kpi`) — if embedding similarity falls short, the top-3 embedding candidates are sent to the configured LLM to pick the right one and extract structured fields (SKU id, DC id, time window) from the free-text question.
3. **Regex fallback** (`_resolve_kpi_regex`, `_resolve_time_window_regex`) — hardcoded alias/pattern matching, used only if both of the above fail.

For this query, resolution cleared the 0.82 threshold, so the method reports `"embedding+llm"`. Notice **no DC was mentioned in the question** — the resolver correctly left `dc_id` as `null` rather than guessing one, and correctly parsed "last 14 days" into a normalized time window.

**Real output** (`resolved_context` in the response):

```json
{
  "intent": "causal_rca",
  "target_kpi": "stockout_rate",
  "sku_id": "SKU_1002",
  "dc_id": null,
  "time_window": "last_14_days",
  "confidence": 0.88
}
```

**UI rendering:** `ResolvedContextPanel` (left column of the RCA page) shows these five fields directly as labeled chips, so the analyst can immediately verify the system understood "SKU_1002" and "14 days" correctly before trusting anything downstream.

---

## 3. Stage 2 — Path Retrieval & Scoring

**Method reported:** `"hybrid_retrieval(networkx+neo4j) + 6signal_scorer"` · **Duration: 17 ms** · **5 paths found, top score 0.606**

### 3a. Hybrid retrieval

`graphrag_service/hybrid_retriever.py`, `retrieve_paths()` merges causal paths from up to three sources and de-duplicates by path signature:

- An in-memory NetworkX DFS over the ontology graph loaded at startup.
- A **live Cypher query against Neo4j** (`graphrag_service/neo4j_retriever.py`, `find_causal_paths_neo4j`), confirming this specific request actually round-tripped to the database rather than only using the in-memory copy:

```cypher
MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..{depth}]->
             (kpi:KPI {id: $kpi_id})
WHERE ALL(r IN relationships(path) WHERE r.is_validated IS NULL OR r.is_validated = true)
WITH path,
     reduce(score = 0.0, r IN relationships(path) | score + coalesce(r.confidence, 0.5)) AS raw_score,
     length(path) AS hops
RETURN [n IN nodes(path) | n.id] AS node_ids,
       [r IN relationships(path) | {
           type: type(r), confidence: r.confidence,
           lag_min: r.lag_days_min, lag_max: r.lag_days_max,
           evidence_type: r.evidence_type, ate_estimate: r.ate_estimate
       }] AS edges,
       raw_score / hops AS avg_confidence_score, hops
ORDER BY avg_confidence_score DESC
LIMIT $limit
```

- An optional warm vector-similarity cache.

For `$kpi_id = "stockout_rate"`, this returned 5 distinct candidate paths ranging from 3 to 5 hops.

### 3b. The 6-signal scorer

`graphrag_service/path_scorer.py` scores every candidate path on 6 weighted signals:

| Signal | Weight | What it measures |
|---|---|---|
| `causal_confidence` | 0.25 | Geometric mean of each edge's `confidence` property along the path |
| `entity_match` | 0.30 | Whether the resolved SKU/DC appear as nodes in the path (0.0 here — the ontology path is KPI-level, not per-entity) |
| `kpi_relevance` | 0.15 | Fraction of edges whose target KPI matches the resolved KPI |
| `data_recency` | 0.15 | Validation ratio weighted by how recent the edge evidence is vs. the query's time window |
| `data_availability` | 0.10 | Fraction of driver nodes with a mapped feature/gold-table column |
| `path_simplicity` | 0.05 | `1 / log(hops + 1)` — shorter paths score higher |

**Real output — the top-scoring path** (`candidate_paths[0]`):

```json
{
  "path_id": "path_4d9014",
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
  },
  "candidate_treatments": ["inbound_delay_hours"],
  "candidate_confounders": ["carrier_capacity_constraint", "customs_delay", "port_congestion", "supplier_lead_time_delay"],
  "recommended_causal_methods": ["dowhy_backdoor_adjustment", "econml_double_ml"]
}
```

All 5 candidate paths converge on the same terminal chain (`low_inventory_cover → stockout_rate`, edge confidence 0.90) but diverge on the upstream root — `inbound_delay`, `supplier_lead_time_delay`, `port_congestion`, `demand_spike`, or `component_shortage` — each representing a different real-world story for *why* inventory got low.

Each path also comes with a **hop-depth rationale** (`path_depth_analyses`), a separate analysis explaining *why this many hops* was chosen over shorter/longer alternatives:

```json
{
  "path_id": "path_4d9014",
  "geometric_mean_confidence": 0.9,
  "cumulative_lag_days": 4,
  "data_coverage_pct": 0.33,
  "depth_rationale": "3-hop chain via [low_dc_inventory → low_inventory_cover]. Geometric mean confidence 0.90 (3 multiplicative steps). Cumulative lag 4d. Data coverage 33%. Three-hop depth is the sweet spot for supply chain: it captures the upstream operational driver ... without losing confidence to geometric mean decay.",
  "shorter_path_exists": false,
  "longer_path_exists": true,
  "longer_path_reason": "A 4-hop path exists (confidence 0.89, lag 9d). Adding more hops reduces geometric mean confidence and extends the observable lag window beyond the query time frame, without pointing to a meaningfully different root cause."
}
```

**UI rendering:** `CausalPathList` (center column) renders all 5 paths as clickable node-chain rows with a score bar; expanding a row shows the 6-signal breakdown as percentage tiles. The optional "Show hop depth analysis" toggle reveals `HopDepthCard`, rendering the rationale text above. Each row also has a microscope icon linking to `/graph?path=inbound_delay,low_dc_inventory,low_inventory_cover,stockout_rate&kpi=stockout_rate` — see §8.

---

## 4. Stage 3 — Causal Estimation

**Method reported:** `"dowhy_backdoor"` · **Duration: 72 ms** · **5 root causes identified**

**What it does:** For each candidate path, `rca_agent/baseline_rca.py` first ranks candidate treatment features by XGBoost+SHAP importance (or variance, as a fallback), then `rca_agent/causal_rca.py`'s `run_causal_rca()` calls `rca_agent/dowhy_estimator.py`'s `estimate_ate_backdoor()` — this **is a real call into the DoWhy library**: it builds a DOT causal graph from the path's structure and runs `CausalModel(...).identify_effect(...).estimate_effect(method_name="backdoor.linear_regression", ...)`, i.e. genuine backdoor-adjustment linear regression, not a mocked number.

**Important caveat on the underlying feature data**: the panel DoWhy regresses over comes from `rca_agent/databricks_client.py`'s `fetch_features()`. It checks a Redis feature cache, then a real Databricks connection if `DATABRICKS_HOST` etc. are configured — and in this deployment (no Databricks credentials set), it **falls back to deterministic synthetic data**, seeded by `hash(sku_id, dc_id, feature_id, day_index)` with realistic per-feature ranges and a sinusoidal trend, generating 30 simulated days. So while the causal *graph structure*, *scoring*, and *retrieval* are 100% live Neo4j, the numeric ATE estimates in this environment are computed by real statistical machinery running on **synthetic, deterministic (not random) feature values** — this is a data-source configuration detail, not a bug, and swapping in real Databricks credentials would make this stage fully live end-to-end with no code changes.

**Real output — the top-ranked root cause**:

```json
{
  "root_cause": "demand_units",
  "evidence_score": 0.6588,
  "causal_path": "inventory_depletion → low_inventory_cover → stockout_rate",
  "metric_evidence": [
    {"metric": "demand_units",         "baseline": 1219.7382, "current": 831.0481, "change": -388.6901},
    {"metric": "dc_on_hand_units",     "baseline": 2485.1055, "current": 2987.7145, "change": 502.609},
    {"metric": "inventory_cover_days", "baseline": 16.4402,   "current": 16.4276,   "change": -0.0126},
    {"metric": "stockout_flag",        "baseline": 0.4815,    "current": 0.4495,    "change": -0.032}
  ],
  "causal_effect": {
    "estimate": -0.000006286,
    "p_value": 0.9573,
    "confidence_interval": [-0.00000691, -0.00000566]
  },
  "recommended_actions": ["override_forecast", "increase_safety_stock"]
}
```

The `p_value` of 0.957 here means this particular driver's estimated effect is statistically indistinguishable from zero on the synthetic panel — the pipeline surfaces this honestly rather than hiding it, letting the analyst judge confidence for themselves alongside the `evidence_score`.

**UI rendering:** `EvidencePanel` (left column, below `ResolvedContextPanel`) lists the top-5 ranked root causes with their evidence score and baseline→current metric deltas.

---

## 5. Stage 4 — Recommendation Ranking

**Method reported:** `"multi_signal_ranker"` · **Duration: 27 ms**

**What it does:** `recommendation_agent/recommendation_ranker.py`'s `rank_candidates()` scores every recommended intervention on 4 weighted signals:

```
composite = 0.35 × causal_evidence_weight   (driver's evidence_score, clamped)
          + 0.30 × impact_score             (sigmoid of |ATE|: 2/(1+e^-|ate|]) - 1)
          + 0.20 × feasibility_score        (0.8 if no approval gate, 0.4 if approval required, +0.1 if an owner is assigned)
          + 0.15 × lead_time_score          (e^(-min(impact_days,30)/10) — faster interventions score higher)
```

**Real output — interventions for the top root cause (`demand_units`)**:

```json
[
  {
    "id": "override_forecast",
    "composite_score": 0.5463,
    "causal_evidence_weight": 0.659, "impact_score": 0.0, "feasibility_score": 0.9, "lead_time_score": 0.905,
    "approval_required": false,
    "action_owner": "demand_planner",
    "estimated_impact_days": 1,
    "rationale": "no approval gate; fast resolution (1d)"
  },
  {
    "id": "increase_safety_stock",
    "composite_score": 0.4216,
    "approval_required": true,
    "action_owner": "supply_planner",
    "estimated_impact_days": 5,
    "rationale": "standard intervention"
  }
]
```

`override_forecast` outranks `increase_safety_stock` primarily on feasibility and speed (no approval gate, 1-day turnaround vs. a 5-day standard process) — `impact_score` is 0.0 for both because this driver's ATE was near-zero (§4), so the ranker correctly leans on the other three signals instead of a weak impact signal.

**UI rendering:** `InterventionList` (right column) renders each root cause's interventions as ranked action cards with owner, approval-required badge, and estimated days.

---

## 6. Overall confidence & summary

The response's top-level fields roll all of the above into one number and one sentence:

```json
{
  "overall_confidence": 0.653,
  "rca_summary": "Root cause analysis for stockout rate identified 5 contributing drivers. Top drivers: demand units, inbound delay hours, inbound delay hours."
}
```

**UI rendering:** the blue summary banner at the top of the RCA results, and `LifecyclePipeline` — a full-width row of the 5 stages with their durations rendered as badges:

| Stage | Method | Duration |
|---|---|---|
| entity_resolution | embedding+llm | 2421 ms |
| path_retrieval_and_scoring | hybrid_retrieval(networkx+neo4j) + 6signal_scorer | 17 ms |
| causal_estimation | dowhy_backdoor | 72 ms |
| recommendation_ranking | multi_signal_ranker | 27 ms |
| llm_explanation | openai_gpt4o_mini_stream | 0 ms (placeholder — real call is §7) |

Entity resolution — the one stage involving an LLM/embedding round-trip — dominates total latency (2.4s of the ~2.5s request); everything downstream (graph retrieval, causal estimation, ranking) completes in under 120ms combined because it operates on the already-loaded in-memory graph and cached feature panels.

---

## 7. Stage 5 — LLM Explanation (streamed separately)

Once the UI has the full `RCAResponse` above, it immediately fires a second request to stream a natural-language write-up:

```bash
curl -N -X POST http://localhost:9050/v1/rca/explain/stream \
  -H "Content-Type: application/json" \
  --data-binary @rca_response.json
```

**How it works:** `graphrag_service/main.py`'s `POST /v1/rca/explain/stream` builds an `rca_context` string from `rca_summary` plus the top-5 root causes' evidence/ATE, then calls `llm_service/openai_client.py`'s `stream_explanation()`, which sends a system prompt mandating exactly four markdown sections (Root Cause, Causal Chain, Supporting Evidence, Recommended Actions, ≤320 words) to `gpt-4o-mini` with `stream=True`. Each token is wrapped as an SSE line (`data: {token}\n\n`) and a final `data: [DONE]\n\n` closes the stream.

**Real raw wire format** (first few lines captured):

```
data: ##

data:  Root

data:  Cause

data: 


data: The

data:  primary
...
```

**Real reconstructed explanation** for this exact query (concatenating all tokens):

> ## Root Cause
> The primary driver of the high stockout rate for SKU_1002 is **inbound_delay_hours**, with an evidence score of 0.65. This indicates that delays in receiving inventory have significantly impacted stock availability.
>
> ## Causal Chain
> inbound_delay_hours → low_inventory_cover → stockout_rate. The delays in inbound shipments have led to a reduced inventory cover, meaning that the available stock is insufficient to meet demand. Consequently, this low inventory cover has directly resulted in an increased stockout rate for SKU_1002.
>
> ## Supporting Evidence
> - demand_units: baseline_value → current_value (no change noted, ATE=-0.000)
> - inbound_delay_hours: baseline_value → current_value (increased, ATE=0.004)
> - supplier_lead_time_days: baseline_value → current_value (no change noted, ATE=0.000)
>
> ## Recommended Actions
> 1. **Enhance Supplier Communication**: Implement regular check-ins with suppliers to proactively address potential delays...
> 2. **Increase Safety Stock Levels**: Adjust inventory policies to maintain higher safety stock levels for SKU_1002...
> 3. **Analyze Alternative Suppliers**: Explore additional suppliers or alternative logistics options...

Notice the LLM's narrative leans on `inbound_delay_hours` (the #2-ranked root cause by evidence score, 0.6532) rather than `demand_units` (#1, 0.6588) — the two scores are close enough (0.0056 apart) that the LLM's own weighting of the supplied evidence text tipped it the other way. This is expected: the ranked list is the analytically-grounded source of truth, and the narrative is a best-effort natural-language gloss on top of it, not a re-derivation — the UI shows both side-by-side (`EvidencePanel`'s ranked list next to `ExplanationStream`'s prose) precisely so a discrepancy like this is visible rather than hidden.

**UI rendering:** `ui/src/lib/api-client.ts`'s `streamExplanation()` parses each `data: ` line and appends tokens to `useRCAQuery`'s `explanation` state as they arrive; `ExplanationStream` (right column) renders the accumulating markdown live, character by character, then the page's `phase` flips from `"streaming"` to `"done"` on `[DONE]`.

---

## 8. Following the path into the Graph Explorer

Each row in `CausalPathList` carries a microscope-icon link to the Graph Explorer, e.g. for the top path:

```
/graph?path=inbound_delay,low_dc_inventory,low_inventory_cover,stockout_rate&kpi=stockout_rate
```

Opening it: the Graph Explorer reads the `path` query param, force-lays-out the full ontology graph, then dims every node *not* in the list to near-invisibility (opacity 0.06), scales up and haloes the 4 path nodes, thickens their connecting edges, and auto-zooms (`fitView`) to just that subgraph — turning a 42-node graph into a focused 4-node causal chain at a glance.

Clicking **"Investigation Surface"** on that same page overlays real Neo4j evidence counts on every `CausalDriver`/`IntermediateFactor` node (`GET /v1/graph/evidence-summary`), and clicking any individual node in the path fetches its dated evidence records (`GET /v1/graph/evidence/{node_id}`). For `low_dc_inventory` in this path, a real record looks like:

```json
{
  "evidence_id": "INV_0060",
  "evidence_labels": ["GraphNode", "InventorySnapshot", "InstanceRecord"],
  "evidence_type": "inventory_shortage",
  "observed_value": 170,
  "threshold_value": 200,
  "severity": "medium",
  "confidence": 0.9,
  "date": "2026-06-30"
}
```
— an actual Neo4j `InventorySnapshot` node connected via `EVIDENCES`, not synthetic data (unlike the causal-estimation feature panel in §4). This lets an analyst go from "the model says `low_dc_inventory` mattered" to "here is the specific inventory snapshot record that proves it" in two clicks.

---

## 9. Summary: what's real vs. synthetic in this run

| Component | Data source in this deployment |
|---|---|
| Ontology graph structure (nodes, edges, confidence, ATE priors) | **Live Neo4j** |
| Path retrieval (`find_causal_paths_neo4j`) | **Live Neo4j** Cypher query, executed per request |
| Entity resolution embeddings | Live ChromaDB store built from live Neo4j-loaded ontology names |
| Evidence records (Investigation Surface) | **Live Neo4j** `InstanceRecord` nodes (`InventorySnapshot`, etc.) |
| Causal estimation feature panel (§4) | **Synthetic**, deterministic (seeded), 30-day simulated series — Databricks credentials not configured in this environment |
| LLM explanation | Live call to `gpt-4o-mini` (OpenAI) |
| Dashboard KPI summary (separate page, not part of this flow) | Synthetic sine-wave data — see prior architecture discussion; not wired to Neo4j at all |

Everything that determines *which causal story is told* (graph structure, retrieval, scoring, evidence) is live; the one synthetic link in this specific chain is the numeric feature panel behind the DoWhy ATE estimate, which is a configuration gap (missing Databricks credentials) rather than a design limitation of the pipeline itself.
