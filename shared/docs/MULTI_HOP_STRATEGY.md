# Multi-Hop Strategy in Supply Chain Causal GraphRAG

> **Scope**: How the system decides which causal paths to traverse, how many hops to follow, how to score competing paths, and which causal estimation method to apply based on depth.

---

## What is a "Hop"?

In the causal knowledge graph, each **edge** is a directed causal relationship:

```
component_shortage ──CAUSES──► supplier_lead_time_delay ──CAUSES──► inbound_delay ──CAUSES──► low_dc_inventory ──CAUSES──► stockout_rate
        hop 1                           hop 2                         hop 3                      hop 4
```

A **hop** is one edge traversal. A 4-hop path has 5 nodes and 4 edges. The "multi-hop strategy" is the set of decisions governing which paths are emitted, why some are deeper than others, and how all candidates are ranked.

---

## The Three Mechanisms

The multi-hop strategy is implemented across three modules that work in sequence:

```
path_retriever.py → path_scorer.py → path_depth_advisor.py
  (which paths?)     (which is best?)    (why this depth?)
```

---

## Mechanism 1 — DFS Terminal-Only Path Retrieval

**File**: `graphrag_service/path_retriever.py`

### Algorithm

```python
VALID_CAUSAL_EDGE_TYPES = {"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}

def find_causal_paths(G, target_kpi, max_depth=5, max_paths=5):
    # DFS traverses BACKWARDS from the KPI toward root causes.
    # A path is only emitted when traversal reaches a terminal node:
    #   - no further valid upstream predecessors, OR
    #   - depth ceiling (max_depth) reached.
```

### Key Design Decisions

**Terminal-only emission**: The DFS does not emit every node it visits. It only records a path when it reaches a genuine root node. This prevents shorter sub-chains (e.g., `inbound_delay → stockout_rate`) from filling the result slots and displacing longer, more specific root-cause paths.

**Reverse traversal**: The graph is traversed upstream (predecessor direction). This naturally discovers root causes rather than effects.

**Edge type whitelist**: Only edges with `type` in `{"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}` are traversable. Business edges (`SUPPLIED_BY`, `STORED_AT`, `SHIPS_TO`) and intervention edges (`MITIGATES`) are invisible to the path retriever.

**Cycle guard**: The path set (`frozenset`) is passed into each DFS frame. Any predecessor already in the current path is skipped, preventing cycles in graphs with back-edges.

**Sort order**: Paths are sorted by `(-len, -first_edge_confidence)` — longer (more specific) paths first, tie-broken by the confidence of the first causal edge.

### Example Output for `stockout_rate`

```
Path 1 (5 hops): component_shortage → supplier_lead_time_delay → inbound_delay → low_dc_inventory → low_inventory_cover → stockout_rate
Path 2 (4 hops): port_congestion → inbound_delay → low_dc_inventory → low_inventory_cover → stockout_rate
Path 3 (4 hops): demand_spike → inventory_depletion → low_dc_inventory → low_inventory_cover → stockout_rate
Path 4 (3 hops): promotion_execution_failure → forecast_error → inventory_depletion → stockout_rate
Path 5 (3 hops): supplier_lead_time_delay → inbound_delay → low_dc_inventory → stockout_rate
```

Note: Path 5 is a strict sub-chain of Path 1. It is only returned because Path 1 reaches `max_paths=5` first from a different root. If `max_paths=1` the system would return only the most specific path.

---

## Mechanism 2 — 6-Signal Composite Scorer

**File**: `graphrag_service/path_scorer.py`

Once paths are retrieved, the system must rank them. The scorer computes a weighted composite of six domain-informed signals. The weights are configurable via `PathScoringWeights` — not hardcoded.

### Signals and Weights

| # | Signal | Default Weight | What It Measures |
|---|---|---|---|
| 1 | `entity_match` | **0.30** | Do path nodes contain the query's SKU/DC IDs? |
| 2 | `causal_confidence` | **0.25** | Geometric mean of edge confidence values along the path |
| 3 | `data_recency` | **0.15** | Fraction of validated edges; penalised if cumulative lag > time window |
| 4 | `kpi_relevance` | **0.15** | Fraction of edges carrying `applicable_kpis` metadata including target KPI |
| 5 | `data_availability` | **0.10** | Fraction of driver nodes with observable features in gold tables |
| 6 | `path_simplicity` | **0.05** | `1 / log(len(path) + 1)` |

### Formula

```
composite = 0.30 × entity_match
          + 0.25 × causal_confidence
          + 0.15 × data_recency
          + 0.15 × kpi_relevance
          + 0.10 × data_availability
          + 0.05 × path_simplicity
```

### Signal Details

#### Signal 1 — Entity Match (0.30, highest weight)

This is the most important signal because the same causal mechanism (e.g., `supplier_lead_time_delay → stockout_rate`) may exist for dozens of SKU/DC combinations. Matching the query entities ensures the system retrieves the *correct instance* of a generic pattern.

- `1.0` if `sku_id` and `dc_id` both appear as path nodes
- `0.5` if no business context is available (can't penalise without context)
- `0.4` partial credit if a node shares a 4-character prefix with the SKU or a 3-character prefix with the DC

#### Signal 2 — Causal Confidence (0.25)

Uses geometric mean, not arithmetic mean. This correctly penalises long chains:

```
3-hop chain: 0.80 × 0.80 × 0.80 → geometric mean = 0.80
5-hop chain: 0.80 × 0.80 × 0.80 × 0.80 × 0.80 → geometric mean = 0.80
```

Wait — they're equal under geometric mean when all edges have the same confidence. The penalty emerges when *different* confidence values are multiplied: a 5-hop chain with one weak link `0.80 × 0.80 × 0.60 × 0.80 × 0.80` has geometric mean `0.758`, lower than a 3-hop chain with `0.80 × 0.80 × 0.80 = 0.800`.

This is the correct behaviour: adding hops is penalised only when it adds *uncertain* causal links.

#### Signal 3 — Data Recency (0.15)

Two sub-components:
1. **Validation ratio**: `validated_edges / total_edges` where `is_validated: true` in edge metadata
2. **Lag penalty**: if the query time window is "7 days" and the path's maximum `lag_days_max` exceeds 7, the score is multiplied by 0.7

The lag penalty prevents the system from recommending a 45-day upstream root cause when the analyst is looking at a 7-day anomaly window — the causal propagation delay means the upstream cause could not have produced the observed effect in that timeframe.

#### Signal 4 — KPI Relevance (0.15)

Each edge in `edges.yaml` carries an `applicable_kpis` list, e.g.:
```yaml
applicable_kpis: [stockout_rate, fill_rate, days_of_supply]
```

A path where all edges declare the target KPI scores 1.0. A path with none scores 0.65 (slight positive credit for v1 ontology edges that predate this field, rather than penalising them).

#### Signal 5 — Data Availability (0.10)

Checks whether each driver/mediator node in the path has observable features mapped in `feature_mapping.yaml`. A path that requires `port_congestion` features but has no gold-table mapping will score lower than a path requiring `supplier_lead_time_days` (which is in `_BASELINE_AVAILABLE_FEATURES`).

#### Signal 6 — Path Simplicity (0.05, lowest weight)

`1 / log(len(path) + 1)` is a mild preference for shorter paths. It has the lowest weight by design: specificity (finding the true root) matters more than brevity. A shorter path that starts at a downstream symptom (e.g., `inbound_delay → stockout_rate`) should not outscore a longer path that starts at the actual root cause (`component_shortage → ... → stockout_rate`).

---

## Mechanism 3 — Hop Depth Advisor

**File**: `graphrag_service/path_depth_advisor.py`

The Hop Depth Advisor explains **why** a specific path has N hops. It does not change the ranking — it provides transparency to analysts and drives the causal method selection.

### Decision Factors (in priority order)

**1. Ontology graph structure**: The graph is the primary determinant. If the only path from `component_shortage` to `stockout_rate` is 5 hops, the system uses 5 hops. The ontology reflects real supply chain causal structures validated by domain experts.

**2. Geometric mean confidence decay**: `explain_hop_depth()` computes the geometric mean confidence per path. A 5-hop chain with one edge at confidence 0.4 has geometric mean ≈ 0.62. The advisor surfaces this alongside the hop count so analysts can judge whether the depth is justified by evidence.

**3. Cumulative lag**: Summing `lag_days_max` across all edges gives the total observable delay window. Example:
```
component_shortage →(lag 14d)→ supplier_lead_time_delay →(lag 7d)→ inbound_delay →(lag 3d)→ ... →(lag 1d)→ stockout_rate
Total cumulative lag: 25 days
```
If the query asks "last 7 days", a 25-day cumulative lag path cannot explain the current anomaly. The advisor flags this in `depth_rationale` and the data_recency scoring signal penalises it.

**4. Data coverage**: The advisor checks what fraction of path nodes have observable features in the gold tables. Low coverage (< 50%) means intermediate states are unobserved — the causal estimator must work with gaps and the ATE estimate is less reliable.

**5. Causal method escalation**: Hop count directly drives which causal estimation methods are recommended via `context_packer._recommended_methods()`:

| Path Length | Methods Used | Reason |
|---|---|---|
| 1–2 hops | DoWhy backdoor (`linear_regression`) | Single treatment-outcome pair; no mediation |
| 3 hops | DoWhy + EconML Double ML | One intermediary; need to decompose direct vs mediated effect |
| 4 hops | EconML Double ML + PyWhy GCM | Multi-hop mediation; heterogeneous treatment effects possible |
| 5+ hops | PyWhy GCM structural causal model | Full Markov factorisation; one mechanism per node in the chain |

### Output Fields

`HopDepthExplanation` exposes all factors so the UI can render them:

```python
@dataclass
class HopDepthExplanation:
    path_id: str
    hops: int
    root_cause: str
    target_kpi: str
    confidence_per_hop: List[float]        # per-edge confidence
    geometric_mean_confidence: float       # joint probability proxy
    cumulative_lag_days: int               # total delay window
    data_coverage_pct: float              # fraction of nodes with observable features
    simplicity_score: float               # 1/log(hops+2)
    method_recommendation: str            # which estimator to use
    depth_rationale: str                  # human-readable explanation
    shorter_path_exists: bool
    shorter_path_reason: str              # why shorter paths were not preferred
    longer_path_exists: bool
    longer_path_reason: str               # why longer paths were not preferred
```

---

## Why Specific Depths Are Chosen

### The Sweet Spot: 3-Hop Chains

Three-hop paths are the most common and best-evidenced in supply chain RCA:

```
supplier_lead_time_delay → inbound_delay → low_dc_inventory → stockout_rate
```

- Geometric mean confidence is still high (3 multiplications vs 5)
- Cumulative lag is typically 5–14 days, fitting most weekly anomaly windows
- All three intermediate nodes (`inbound_delay_hours`, `dc_on_hand_units`) have observable features
- DoWhy backdoor alone is sufficient — no mediation decomposition needed

### Why Not Always Use 1-Hop?

A 1-hop path (`inbound_delay → stockout_rate`) is operationally useless. It attributes the stockout to a symptom rather than a root cause. The analyst already knows inbound delays correlate with stockouts. The value is tracing *why* inbound delays occurred.

The `entity_match` signal (0.30 weight) and `path_simplicity` (0.05 weight) deliberately make simplicity low-weight. A shorter path that starts at an intermediate state will almost always score lower than a longer path starting at a genuine root cause, because the root-cause path matches the actual supply chain causal structure.

### Why Not Always Use 5-Hop?

A 5-hop path multiplies 5 causal probabilities together. If any edge in the chain has confidence 0.50, the geometric mean confidence falls. Additionally, a 45-day cumulative lag on a 5-hop chain cannot explain a 7-day anomaly. The data_recency signal penalises this.

The system returns 5-hop paths only when:
- The ontology has no shorter terminal path from a root cause to the KPI
- The intermediate edges are all high-confidence (≥ 0.75) and well-validated
- The cumulative lag fits the query time window

---

## Confidence Decay Across Hops

This is the most important quantitative property of the multi-hop strategy:

```
2-hop: conf_A × conf_B                  = 0.80 × 0.85                           = 0.680
3-hop: conf_A × conf_B × conf_C         = 0.80 × 0.85 × 0.75                    = 0.510
4-hop: conf_A × conf_B × conf_C × D     = 0.80 × 0.85 × 0.75 × 0.70            = 0.357
5-hop: conf_A × ... × conf_E            = 0.80 × 0.85 × 0.75 × 0.70 × 0.80     = 0.286
```

Geometric mean shows this clearly:

| Hops | Joint probability | Geometric mean |
|---|---|---|
| 2 | 0.680 | 0.825 |
| 3 | 0.510 | 0.795 |
| 4 | 0.357 | 0.773 |
| 5 | 0.286 | 0.757 |

The geometric mean is used (not joint probability) because it is normalized by chain length and allows fair comparison across paths of different depths. The `causal_confidence` signal in the scorer uses geometric mean.

---

## Causal Method Escalation by Hop Count

The `context_packer._recommended_methods()` function returns a list that grows with path length:

```python
def _recommended_methods(path, G):
    n_edges = len(path) - 1
    methods = ["dowhy_backdoor_adjustment"]
    if n_edges >= 3:
        methods.append("econml_double_ml")
    if "historical_correlation" in evidence_types or n_edges >= 4:
        methods.append("pywhy_gcm")
    return methods
```

The `causal_model_registry.py` maps these strings to estimator classes at runtime. Currently, only `dowhy_backdoor_adjustment` is fully implemented. `econml_double_ml` and `pywhy_gcm` are registered stubs that fall back to DoWhy.

### Why Escalation is Necessary

**2 hops**: `treatment → outcome`
DoWhy backdoor can directly estimate ATE = E[Y | do(T=1)] - E[Y | do(T=0)] with linear regression.

**3 hops**: `treatment → mediator → outcome`
The total effect splits into direct (`treatment → outcome`) and indirect (`treatment → mediator → outcome`). DoWhy estimates total effect correctly; EconML Double ML decomposes it into direct and mediated components.

**4+ hops**: Multiple mediators, potential heterogeneous treatment effects
Different SKUs/DCs may respond differently to the same root cause (heterogeneous treatment effects). PyWhy GCM fits one structural mechanism per node in the graph, allowing attribution of each node's contribution to the total effect.

---

## Improvements Brainstormed (and Implementation Status)

| # | Improvement | Status | Complexity |
|---|---|---|---|
| 1 | **Temporal validity filtering**: Only traverse edges where `valid_from ≤ query_date ≤ valid_to` | Partially implemented (lag penalty in data_recency) | Medium |
| 2 | **Heterogeneous path scoring**: Use SKU/DC-specific edge ATEs from `ate_estimate` in edges.yaml instead of generic confidence | Edge ATEs populated in YAML; not yet used in scorer | Medium |
| 3 | **Dynamic depth ceiling**: Lower `max_depth` for short time windows (7-day query → max 3 hops); raise it for trend queries (90-day → 6 hops) | Not implemented | Low |
| 4 | **Vector-based path retrieval**: Store historical query→path pairs in ChromaDB; retrieve similar past queries as additional path candidates | Architected (`vector_retriever.py` stub exists) | High |
| 5 | **Refutation-driven re-ranking**: Run DoWhy's placebo treatment test; paths that fail refutation drop in rank | Architected (`refutation_suite.py` stub exists) | High |

---

## Quick Reference

```
Query → Entity Resolution → find_causal_paths(G, kpi, max_depth=5, max_paths=5)
                                    ↓
                          DFS backward from KPI
                          Emit only terminal paths
                          Sort: longer first, then by first-edge confidence
                                    ↓
                          score_path_with_breakdown()
                          composite = Σ(weight × signal) for 6 signals
                                    ↓
                          pack_path() → OntologyMappings
                          treatments, confounders, features, gold tables
                          recommended_methods (escalates with hop count)
                                    ↓
                          run_baseline_rca() → XGBoost + SHAP → evidence_score
                          run_causal_rca()   → DoWhy ATE → causal_effect
                                    ↓
                          explain_hop_depth() → depth rationale, method recommendation
                                    ↓
                          rank_interventions_with_context() → ranked actions
```
