# Neo4j Integration & Causal Knowledge Graph Roadmap

> **Audience**: Engineering leads and engagement architects  
> **Current state**: NetworkX in-memory graph loaded from YAML files at startup  
> **Target state**: Live Neo4j Aura or Enterprise instance as the authoritative graph backend  

---

## Part 1 — Connecting a Live Neo4j Graph

### Architecture: Dual-Backend Protocol

The system is already architected for this. `path_retriever.py`, `path_scorer.py`, and `context_packer.py` all operate on a `nx.DiGraph` object. The upgrade path is to implement a `GraphBackend` protocol so both NetworkX (for tests and offline use) and Neo4j (for production) are swappable.

```
config/settings.py  →  GRAPH_BACKEND = "neo4j"  |  "networkx"
                               ↓
graph_loader/graph_backend.py  →  protocol definition
graph_loader/networkx_loader.py  →  existing (unchanged)
graph_loader/neo4j_loader.py  →  NEW: reads from Neo4j
                               ↓
graphrag_service/main.py  →  _get_graph() selects backend at startup
```

---

### Step 1 — Neo4j Instance Options

| Option | Best for | Setup time |
|---|---|---|
| **Neo4j Aura Free** (cloud) | Demo / PoC — managed, zero infra | 10 min |
| **Neo4j Aura Enterprise** | Production — HA, backups, audit logs | 1 day (procurement) |
| **Docker (local)** | Development / CI | 5 min |
| **Neo4j Enterprise on-prem** | Air-gapped enterprise deployments | 1–2 weeks |

**Recommended for PoC**: Neo4j Aura Free (aura.neo4j.io) — no credit card, 1 GB free, available in minutes.

**Docker for local dev**:
```yaml
# docker-compose.yml addition
neo4j:
  image: neo4j:5.18-community
  ports:
    - "7474:7474"   # Browser UI
    - "7687:7687"   # Bolt protocol
  environment:
    NEO4J_AUTH: neo4j/changeme
    NEO4J_PLUGINS: '["graph-data-science", "apoc"]'
  volumes:
    - neo4j_data:/data
```

---

### Step 2 — Install the Python Driver

```bash
.venv/bin/pip install neo4j
```

Add to `requirements/base.txt`:
```
neo4j>=5.18.0
```

---

### Step 3 — Config Settings

Add to `config/settings.py`:

```python
# Neo4j
graph_backend: Literal["networkx", "neo4j"] = "networkx"
neo4j_uri: str = "bolt://localhost:7687"
neo4j_user: str = "neo4j"
neo4j_password: Optional[SecretStr] = None
neo4j_database: str = "neo4j"
```

Add to `.env`:
```
GRAPH_BACKEND=neo4j
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io   # Aura URI
NEO4J_USER=neo4j
NEO4J_PASSWORD=<your-aura-password>
```

---

### Step 4 — Implement `graph_loader/neo4j_client.py`

```python
from neo4j import GraphDatabase, Driver
from functools import lru_cache
from config.settings import get_settings

@lru_cache(maxsize=1)
def get_driver() -> Driver:
    s = get_settings()
    return GraphDatabase.driver(
        s.neo4j_uri,
        auth=(s.neo4j_user, s.neo4j_password.get_secret_value()),
        max_connection_pool_size=50,
    )

def run_read(cypher: str, params: dict = {}) -> list[dict]:
    driver = get_driver()
    with driver.session(database=get_settings().neo4j_database) as session:
        result = session.run(cypher, **params)
        return [dict(record) for record in result]

def close_driver() -> None:
    get_driver().close()
    get_driver.cache_clear()
```

---

### Step 5 — Implement `graph_loader/neo4j_loader.py`

This replaces `networkx_loader.py` for the Neo4j backend. It fetches nodes and edges from Neo4j and builds the same `nx.DiGraph` the rest of the pipeline expects (so zero changes required downstream).

```python
import networkx as nx
from .neo4j_client import run_read

CAUSAL_TYPES = {"CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"}

def build_graph_from_neo4j() -> nx.DiGraph:
    """Fetch nodes and causal edges from Neo4j and build a NetworkX DiGraph."""
    G = nx.DiGraph()

    # Fetch all ontology nodes
    nodes = run_read("""
        MATCH (n:OntologyNode)
        RETURN n.id AS id,
               n.name AS name,
               labels(n)[0] AS label,
               n.description AS description,
               properties(n) AS props
    """)
    for row in nodes:
        G.add_node(
            row["id"],
            name=row["name"],
            label=row["label"],
            description=row.get("description", ""),
            **{k: v for k, v in (row.get("props") or {}).items()
               if k not in ("id", "name", "description")},
        )

    # Fetch all causal edges
    edges = run_read(f"""
        MATCH (a:OntologyNode)-[r]->(b:OntologyNode)
        WHERE type(r) IN {list(CAUSAL_TYPES) + ["MITIGATES", "SUPPLIED_BY", "SHIPS_TO", "STORED_AT"]}
        RETURN a.id AS source,
               b.id AS target,
               type(r) AS type,
               r.confidence AS confidence,
               r.lag_days_min AS lag_days_min,
               r.lag_days_max AS lag_days_max,
               r.is_validated AS is_validated,
               r.ate_estimate AS ate_estimate,
               r.applicable_kpis AS applicable_kpis,
               r.evidence_type AS evidence_type
    """)
    for row in edges:
        G.add_edge(
            row["source"],
            row["target"],
            type=row["type"],
            confidence=float(row.get("confidence") or 0.5),
            lag_days_min=row.get("lag_days_min"),
            lag_days_max=row.get("lag_days_max"),
            is_validated=bool(row.get("is_validated", False)),
            ate_estimate=row.get("ate_estimate"),
            applicable_kpis=row.get("applicable_kpis") or [],
            evidence_type=row.get("evidence_type"),
        )

    return G
```

---

### Step 6 — Wire into `graphrag_service/main.py`

Replace the `_get_graph()` function:

```python
@lru_cache(maxsize=1)
def _get_graph() -> nx.DiGraph:
    settings = get_settings()
    if settings.graph_backend == "neo4j":
        from graph_loader.neo4j_loader import build_graph_from_neo4j
        return build_graph_from_neo4j()
    # Fallback: YAML-backed NetworkX (current behaviour)
    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / settings.ontology_dir
    return build_graph(ontology_dir / "nodes.yaml", ontology_dir / "edges.yaml")
```

That is the **complete integration** — no other file changes required. The rest of the pipeline (path retriever, scorer, causal estimator) receives the same `nx.DiGraph` regardless of backend.

---

### Step 7 — Load the YAML Ontology into Neo4j (One-Time Seed)

Create `graph_loader/neo4j_seed.py` — reads `nodes.yaml` + `edges.yaml` and upserts to Neo4j using `MERGE` semantics (idempotent, safe to re-run):

```python
import yaml
from pathlib import Path
from .neo4j_client import run_read
from neo4j import GraphDatabase
from config.settings import get_settings

def seed_from_yaml(ontology_dir: Path) -> dict:
    s = get_settings()
    driver = GraphDatabase.driver(s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password.get_secret_value()))

    nodes = yaml.safe_load((ontology_dir / "nodes.yaml").read_text()) or []
    edges = yaml.safe_load((ontology_dir / "edges.yaml").read_text()) or []

    with driver.session() as session:
        # Schema constraints (idempotent)
        session.run("CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:OntologyNode) REQUIRE n.id IS UNIQUE")
        session.run("CREATE INDEX kpi_label IF NOT EXISTS FOR (k:KPI) ON (k.id)")
        session.run("CREATE INDEX driver_label IF NOT EXISTS FOR (d:CausalDriver) ON (d.id)")

        node_count = 0
        for node in nodes:
            label = node.get("label", "OntologyNode")
            session.run(
                f"MERGE (n:OntologyNode:{label} {{id: $id}}) SET n += $props",
                id=node["id"],
                props={k: v for k, v in node.items() if k != "id"},
            )
            node_count += 1

        edge_count = 0
        for edge in edges:
            rel_type = edge.get("type", "RELATES_TO")
            props = {k: v for k, v in edge.items() if k not in ("source", "target", "type")}
            session.run(
                f"""
                MATCH (a:OntologyNode {{id: $src}})
                MATCH (b:OntologyNode {{id: $tgt}})
                MERGE (a)-[r:{rel_type}]->(b)
                SET r += $props
                """,
                src=edge["source"], tgt=edge["target"], props=props,
            )
            edge_count += 1

    driver.close()
    return {"nodes_upserted": node_count, "edges_upserted": edge_count}

if __name__ == "__main__":
    result = seed_from_yaml(Path("ontology"))
    print(f"Seeded: {result}")
```

Run once:
```bash
GRAPH_BACKEND=neo4j NEO4J_URI=... NEO4J_PASSWORD=... \
  PYTHONPATH=. .venv/bin/python -m graph_loader.neo4j_seed
```

---

### Step 8 — Graph Refresh Strategy

| Event | Action |
|---|---|
| Ontology YAML edited | Re-run `neo4j_seed.py` (MERGE upserts, no data loss) |
| New ATE estimates from RCA run | `MATCH (a)-[r]->(b) WHERE r.source_node = $id SET r.ate_estimate = $ate` |
| RCA confidence updates | Cypher `SET r.confidence = $new_conf` on affected edges |
| Ontology version bump | Add `_ontology_version` property to all nodes; query by version for regression testing |

---

## Part 2 — Causal Knowledge Graph Build Roadmap

### Phase 0 — Baseline Graph (Current, Complete)

```
Nodes:   ~42 (YAML-backed)
Edges:   ~42
Backend: NetworkX in-memory
Source:  Manual SME-authored YAML
KPIs:    stockout_rate, fill_rate, otifd, days_of_supply
Drivers: 8 causal drivers
ATE:     Populated for core edges from DoWhy estimation
```

**Gap**: No supplier tier-2 nodes, no logistics network, no risk taxonomy, no port/lane topology. RCA returns correct results for core supply chain paths but cannot explain geopolitical risk, port congestion, or customs delays at graph level.

---

### Phase 1 — Supply Chain Ontology Expansion (Weeks 1–4)

**Goal**: Grow to ~120 nodes, ~250 edges. Cover all scenarios a planner or engagement leader would ask about.

#### 1.1 Multi-Tier Supplier Network

Add to `ontology/nodes.yaml`:

```yaml
# Tier-2 supplier (component provider to Supplier_A)
- id: Supplier_B
  label: Supplier
  name: Tier-2 Component Supplier
  tier_level: 2
  country_of_origin: CN

# Backup supplier (alternative source)
- id: Supplier_C
  label: Supplier
  name: Backup Supplier (APAC)
  tier_level: 1
  country_of_origin: VN
  lead_time_delta_days: 5
```

Add edges:
```yaml
- source: Supplier_B
  target: Supplier_A
  type: SUPPLIES_TO
  confidence: 0.90
  lag_days_min: 21
  lag_days_max: 45

- source: component_shortage
  target: supplier_lead_time_delay
  type: CAUSES
  confidence: 0.82
  lag_days_min: 3
  lag_days_max: 14
  applicable_kpis: [stockout_rate, fill_rate]
```

#### 1.2 Logistics Network (Ports, Lanes, Carriers)

```yaml
nodes:
  - id: port_shanghai
    label: LogisticsNode
    name: Port of Shanghai
    port_code: CNSHA
    congestion_index: 0.72

  - id: port_los_angeles
    label: LogisticsNode
    name: Port of Los Angeles
    port_code: USLAX
    congestion_index: 0.55

  - id: Lane_Shanghai_East
    label: LogisticsNode
    name: Shanghai → DC_EAST Lane
    mode: ocean_freight
    avg_transit_days: 28

  - id: Carrier_DHL
    label: LogisticsNode
    name: DHL Supply Chain
    service_level: express

edges:
  - source: port_congestion
    target: inbound_delay
    type: CAUSES
    confidence: 0.78
    lag_days_min: 1
    lag_days_max: 21
    applicable_kpis: [stockout_rate, fill_rate, days_of_supply]

  - source: Carrier_DHL
    target: Lane_Shanghai_East
    type: OPERATES_ON

  - source: Lane_Shanghai_East
    target: DC_EAST
    type: DELIVERS_TO
    avg_transit_days: 28
```

#### 1.3 Risk Taxonomy

```yaml
nodes:
  - id: geopolitical_risk
    label: Risk
    name: Geopolitical Disruption Risk
    risk_category: external
    examples: "tariffs, trade restrictions, sanctions"

  - id: demand_volatility_risk
    label: Risk
    name: Demand Volatility Risk
    risk_category: commercial
    examples: "promotional spikes, seasonal surges, viral trends"

  - id: supplier_concentration_risk
    label: Risk
    name: Single-Source Supplier Risk
    risk_category: operational

edges:
  - source: geopolitical_risk
    target: port_congestion
    type: AMPLIFIES
    confidence: 0.65
    lag_days_min: 7
    lag_days_max: 90

  - source: demand_volatility_risk
    target: demand_spike
    type: AMPLIFIES
    confidence: 0.75
    lag_days_min: 0
    lag_days_max: 3
```

#### 1.4 Extended KPIs

| KPI ID | Display Name | Formula | Direction |
|---|---|---|---|
| `perfect_order_rate` | Perfect Order Rate | % orders delivered on time, complete, damage-free | Higher is better |
| `supplier_otd` | Supplier OTD | % purchase orders received on time | Higher is better |
| `greenhouse_gas_emissions` | GHG Emissions (scope 3) | CO2e per unit shipped | Lower is better |
| `working_capital_days` | Working Capital Days | DIO + DSO - DPO | Lower is better |

---

### Phase 2 — ATE Population from Historical Data (Weeks 5–8)

**Goal**: Replace manually estimated `ate_estimate` values in edge metadata with statistically validated values from historical RCA runs.

#### 2.1 Automated ATE Pipeline

After each RCA run, write estimates back to Neo4j:

```python
# In rca_agent/causal_rca.py — post estimation
if causal_effect and settings.graph_backend == "neo4j":
    from graph_loader.neo4j_client import run_write
    run_write("""
        MATCH (a:OntologyNode {id: $treatment})-[r]->(b:OntologyNode {id: $outcome})
        SET r.ate_estimate = $ate,
            r.ate_ci_lower = $ci_lower,
            r.ate_ci_upper = $ci_upper,
            r.ate_updated_at = datetime(),
            r.ate_p_value = $p_value,
            r.ate_n_samples = $n_samples
    """, treatment=treatment, outcome=outcome, ate=ate, ...)
```

#### 2.2 ATE Confidence Banding

Define three evidence tiers that are shown in the UI:

| Tier | Criteria | Badge |
|---|---|---|
| Gold | p < 0.05, n > 500 samples, refutation passed | `✓ Validated` (green) |
| Silver | p < 0.10, n > 100 samples | `~ Probable` (amber) |
| Bronze | Manual SME estimate, no data validation | `⊙ SME Estimate` (gray) |

#### 2.3 Refutation Loop

After each ATE estimate:
1. **Placebo treatment test** — replace treatment variable with random noise; ATE should go to ~0
2. **Random common cause** — add a synthetic confounder; ATE should not change significantly
3. **Data subset robustness** — estimate on 80% random subsets × 10; check ATE stability

If any test fails, mark the edge `is_validated: false` and set `evidence_quality: "inconclusive"`.

---

### Phase 3 — Ontology-Driven RCA Expansion (Weeks 9–12)

**Goal**: The knowledge graph becomes the source of truth for which RCA questions can be asked, not the Python code.

#### 3.1 KPI Ontology Registry

Each KPI node in Neo4j carries:
```cypher
(:KPI {
  id: "stockout_rate",
  name: "Stockout Rate",
  formula: "stockout_events / demand_events",
  directionality: "lower_is_better",
  gold_table: "supply_chain.kpis.daily_kpi_summary",
  outcome_column: "stockout_flag",
  alert_threshold: 0.08,
  applicable_grains: ["sku_dc_day", "sku_dc_week"]
})
```

The `entity_resolver.py` disambiguation uses these properties to ground LLM entity resolution. The `context_packer.py` reads `outcome_column` instead of hardcoding `_flag` suffix logic.

#### 3.2 Intervention Feasibility Matrix

Each `MITIGATES` edge from intervention to driver carries operational metadata:

```cypher
(:Intervention {id: "activate_alternate_supplier"})-[:MITIGATES {
  approval_required: true,
  approver_role: "VP Supply Chain",
  lead_time_days: 3,
  estimated_ate_reduction: 0.25,
  applicable_seasons: ["all"],
  cost_category: "high"
}]->(:CausalDriver {id: "supplier_lead_time_delay"})
```

The recommendation ranker reads these properties directly from Neo4j rather than the hardcoded `_ACTIONS` dict in `baseline_rca.py`.

#### 3.3 Temporal Validity Windows

All causal edges should carry validity windows so the path scorer can filter edges that are seasonally inapplicable:

```cypher
MATCH ()-[r:CAUSES]->()
WHERE r.valid_from IS NOT NULL
  AND (date(r.valid_from) > date() OR date(r.valid_to) < date())
SET r._currently_valid = false
```

Schedule this as a daily Neo4j scheduled procedure.

---

### Phase 4 — Graph Analytics Layer (Weeks 13–16)

**Goal**: Surface graph-native insights that flat Python code cannot compute.

#### 4.1 Neo4j Graph Data Science (GDS)

Install the GDS plugin (included in Aura Enterprise). This enables:

| Algorithm | Use case |
|---|---|
| PageRank on causal edges | Which CausalDriver nodes have the most downstream influence on KPIs? |
| Betweenness centrality | Which intermediate nodes are the highest-risk bottlenecks? |
| Community detection (Louvain) | Which clusters of nodes share causal mechanisms? |
| Shortest path (Dijkstra) | What is the highest-confidence causal path from any driver to a KPI? |

```cypher
// Example: PageRank to find most influential causal drivers
CALL gds.pageRank.stream('causal-graph', {
  relationshipTypes: ['CAUSES', 'CONTRIBUTES_TO', 'MEDIATES'],
  dampingFactor: 0.85
})
YIELD nodeId, score
MATCH (n) WHERE id(n) = nodeId AND n:CausalDriver
RETURN n.name AS driver, score
ORDER BY score DESC LIMIT 10
```

Expose via `GET /v1/graph/analytics/influence-ranking` — gives planners a pre-computed list of "most dangerous" causal drivers.

#### 4.2 Similar RCA Case Retrieval

Store past RCA run summaries as nodes in Neo4j:

```cypher
(:RCACase {
  id: "rca_20260615_sku1001",
  query: "Why did stockout rate increase for SKU_1001?",
  root_cause: "supplier_lead_time_delay",
  ate: -0.0058,
  intervention_taken: "expedite_po",
  outcome_improvement: 0.12,
  created_at: datetime()
})-[:IDENTIFIED_BY]->(:CausalDriver {id: "supplier_lead_time_delay"})
```

When a planner asks a new query, Neo4j `vector.similarity` or Cypher pattern-matching surfaces similar past cases. This is the memory layer that turns individual RCA runs into institutional knowledge.

---

## Implementation Checklist

### Neo4j Connection (3–5 days)

- [ ] Add `neo4j` to `requirements/base.txt`
- [ ] Add `neo4j_*` settings to `config/settings.py` and `.env.example`
- [ ] Create `graph_loader/neo4j_client.py` (driver singleton, `run_read`, `run_write`)
- [ ] Create `graph_loader/neo4j_loader.py` (Cypher → NetworkX DiGraph)
- [ ] Create `graph_loader/neo4j_seed.py` (YAML → Neo4j MERGE upsert)
- [ ] Update `graphrag_service/main.py` `_get_graph()` to select backend via settings
- [ ] Add `GRAPH_BACKEND=neo4j` branch to `start_backend.sh` comments
- [ ] Write `tests/integration/test_neo4j_loader.py` with testcontainers

### Knowledge Graph Build (8–12 weeks)

- [ ] **Week 1–2**: Tier-2 supplier nodes + edges; logistics network (ports, lanes, carriers)
- [ ] **Week 2–3**: Risk taxonomy (geopolitical, demand volatility, supplier concentration)
- [ ] **Week 3–4**: Extended KPIs (perfect_order_rate, supplier_otd, GHG, working_capital)
- [ ] **Week 5–6**: ATE writeback pipeline from RCA runs; evidence tier classification
- [ ] **Week 7–8**: Refutation loop integration; `is_validated` automation
- [ ] **Week 9–10**: KPI ontology registry; intervention feasibility matrix in Neo4j
- [ ] **Week 11–12**: Temporal validity windows; scheduled validation procedure
- [ ] **Week 13–16**: GDS plugin — PageRank, betweenness centrality; similar-case retrieval

---

## Verification Gates

| Gate | Test | Pass criterion |
|---|---|---|
| Connection | `python -m graph_loader.neo4j_client` | Connects, prints node count > 0 |
| Seed | Re-run `neo4j_seed.py` twice | No duplicates (MERGE idempotent) |
| Graph parity | `build_graph_from_neo4j()` vs NetworkX baseline | Same node/edge count; same DFS paths returned |
| End-to-end | `POST /v1/rca/query` with `GRAPH_BACKEND=neo4j` | HTTP 200, same root causes as YAML backend |
| Regression | All existing unit tests pass | `pytest tests/unit/` green |
| ATE writeback | Run RCA, then query Neo4j for updated `ate_estimate` | Value matches `causal_effect.estimate` in API response |

---

## Environment Variables Summary

```bash
# .env additions for Neo4j
GRAPH_BACKEND=neo4j
NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
NEO4J_USER=neo4j
NEO4J_PASSWORD=<your-password>
NEO4J_DATABASE=neo4j

# Keep GRAPH_BACKEND=networkx for local dev without Neo4j
```
