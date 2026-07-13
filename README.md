# Supply Chain Causal Knowledge Graph and GraphRAG

This repository contains a reference implementation for a causal knowledge graph and a Graph‑based Retrieval‑Augmented Generation (GraphRAG) service to support root cause analysis (RCA) in supply‑chain operations.  The goal of this project is to provide a well‑structured starting point for building a platform that can explain why key performance indicators (KPIs) change by traversing causal relationships in a knowledge graph, retrieving relevant data features and interventions, and handing this context to downstream RCA and recommendation engines.

The implementation is organised into several top‑level packages:

- **docs/** – Markdown documents that describe the architecture, ontology design, graph retrieval workflow, RCA agent design, API contracts, implementation roadmap, and the Neo4j data model (`docs/neo4j_data_model.md`).
- **ontology/** – YAML files defining the ontology nodes, edges and mappings between causal drivers, KPIs, data features and interventions.  These files are loaded into Neo4j, which is the GraphRAG service's only graph data source at runtime (see below).
- **cypher/** – Deterministic, reviewable Cypher scripts generated from the ontology YAML (`python -m graph_loader.generate_cypher`) — constraints/indexes, ontology node/relationship loading, and validation queries. Committed as first‑class artifacts; regenerate rather than hand‑edit.
- **graph_loader/** – Scripts to load the ontology into Neo4j, generate the `cypher/` scripts, and validate consistency both before (`validate_graph.py`, YAML) and after (`validate_neo4j_graph.py`, live graph) loading. `neo4j_client.py` is a pooled, production Neo4j client (not a stub).
- **graphrag_service/** – A FastAPI application implementing the GraphRAG retrieval APIs.  It resolves user intents, selects seed nodes, traverses the graph to find causal paths, scores and packs them into a structured RCA context.  Neo4j is the single source of truth for graph data: at startup, `main._get_graph()` builds the in‑memory NetworkX graph by querying live Neo4j (there is no YAML/file fallback — the app fails to start if Neo4j is unreachable). Retrieval then combines fast in‑process DFS over that Neo4j‑sourced graph with fresh live Cypher queries (`hybrid_retriever.py`) — see `docs/neo4j_data_model.md` §10.
- **rca_agent/** – Orchestrates baseline (XGBoost/SHAP) and causal (DoWhy backdoor adjustment, EconML double-ML, PyWhy-GCM) RCA given the context returned by GraphRAG, with a DoWhy refutation suite gating the batch ATE re-estimation job (`batch_reestimation.py`). Feature/KPI data comes from `databricks_client.py`: real Delta tables when `DATABRICKS_HOST`/`DATABRICKS_HTTP_PATH`/`DATABRICKS_TOKEN` are set in `.env`, otherwise a simulated live feed (a rolling window anchored to the real calendar, not a fixed dataset — see the module docstring) so the pipeline runs the same code path with or without live credentials.
- **recommendation_agent/** – Modules to map validated root causes to actionable interventions and rank them based on feasibility and impact.
- **infrastructure/** – Redis client, feature cache/warming, and the in-process APScheduler (`scheduler.py`) that runs the incremental graph sync and batch ATE re-estimation jobs.
- **observability/** – Structured logging (structlog), Prometheus metrics (`/metrics`), and MLflow run tracking for the causal pipeline — all wired into `graphrag_service/main.py` and `rca_agent/causal_rca.py`.
- **tests/** – Unit, integration, and causal-correctness tests (`tests/causal/` — a known-ATE recovery test and a refutation-suite test against a real `dowhy.CausalModel`).

Production-readiness status: the causal inference, live-data plumbing (with a simulated fallback), graph auto-refresh, scheduled batch re-estimation, and CI are real and exercised end-to-end against a live Neo4j instance — this is no longer a pure scaffold. What's still environment-specific: real Databricks credentials (only tested against the simulated feed here — drop `.env` credentials into the client environment to go live), and a secrets-manager integration beyond `.env`/docker-compose if deploying somewhere other than the bundled compose stack. See `docs/causal_reestimation_design.md` for the design rationale behind the live-data and re-estimation architecture.

## Getting Started

1. Install the required dependencies:

   ```bash
   pip install -r requirements/base.txt
   ```

2. Explore the ontology files under `ontology/`.  These YAML files define the node and edge types, KPI definitions, feature mappings and intervention mappings.  Modify them to reflect your actual supply‑chain domain, then regenerate `cypher/` and reload (commands below).

3. (Optional) Run the NetworkX loader to build an in‑memory graph, used by the GraphRAG service today:

   ```bash
   python -m graph_loader.networkx_loader
   ```

4. Start the GraphRAG service using the provided script, which binds to the port (`9050`) the bundled UI expects and enables hot‑reload for every backend package:

   ```bash
   ./start_backend.sh
   ```

   (Running `uvicorn graphrag_service.main:app --reload` directly also works, but it binds to Uvicorn's default port `8000`, which will *not* match the UI's default proxy target — use `./start_backend.sh` unless you also update `ui/.env.local`'s `FASTAPI_URL` to match.)

   The service exposes API endpoints under `/v1/rca/*` and `/v1/graph/*`. `docs/api_contracts.md` predates several of these routes — treat `graphrag_service/main.py` and `graphrag_service/schemas.py` as the source of truth, or see `docs/end_to_end_execution.md` for a fully worked example against the current API.

5. Start the Next.js UI (in a separate terminal):

   ```bash
   ./start_ui.sh
   ```

   This installs `ui/node_modules` on first run and serves the UI at `http://localhost:9002`, proxying `/api/v1/*` to the backend started in step 4. See `docs/end_to_end_execution.md` for a full walkthrough of the dashboard, RCA, graph, and settings pages.

6. Review the `rca_agent` and `recommendation_agent` packages. `rca_agent` runs real DoWhy/EconML/GCM models today (see `docs/causal_reestimation_design.md`); to point it at a live Databricks workspace instead of the simulated feed, set `DATABRICKS_HOST`/`DATABRICKS_HTTP_PATH`/`DATABRICKS_TOKEN` in `.env` and uncomment nothing further — the connector is already installed and gated at runtime by those settings.

## Neo4j Setup

**Assumptions**: a Neo4j 5.x instance (Community or Enterprise, self‑hosted or Aura) is already running and reachable — this repo does not provision one. Native `CREATE FULLTEXT INDEX` support is required (available since Neo4j 4.x; no APOC plugin needed).

### Required `.env` variables

| Variable | Default | Description |
|---|---|---|
| `NEO4J_URI` | `bolt://localhost:7687` | Bolt connection URI |
| `NEO4J_USER` | `neo4j` | Database user |
| `NEO4J_PASSWORD` | `neo4j` | Database password — never hardcode this; it is only ever read from `.env`/the environment via `config.settings` |
| `NEO4J_DATABASE` | `neo4j` | Target database name |
| `NEO4J_MAX_POOL_SIZE` | `50` | Driver connection pool size |
| `ONTOLOGY_DIR` | `ontology` | Path to the ontology YAML directory |
| `ONTOLOGY_VERSION` | `2.0.0` | Stamped onto every loaded node/relationship as `ontology_version` |

### Commands

```bash
# 1. Validate the ontology YAML sources (duplicate ids, dangling edges,
#    approved labels/relationship types, required properties, KPI/feature/
#    intervention completeness). Exits non-zero on any failure.
python -m graph_loader.validate_graph

# 2. (Optional) (Re)generate mock business-instance data — 100 entries per
#    label (Customer, PurchaseOrder, InventorySnapshot, DemandForecastSnapshot,
#    Shipment, KPIObservation), deterministic and ontology-linked via EVIDENCES
#    edges to CausalDriver/IntermediateFactor nodes. Skip this if
#    ontology/mock_data/ already contains what you want loaded.
python -m graph_loader.mock_data_generator

# 3. Generate the reviewable Cypher scripts under cypher/ (no DB writes).
#    Includes 03_/04_ mock-instance scripts automatically if mock data exists.
python -m graph_loader.generate_cypher

# 4. Load everything into Neo4j — creates constraints/indexes first, then
#    upserts ontology nodes/edges, then mock instance data if present
#    (idempotent; safe to re-run).
python -m graph_loader.load_all --execute --strict
#   (ontology only, skipping mock data: add --ontology-only)
#   (or, without the argparse CLI: python -m graph_loader.neo4j_loader for
#    ontology only, then python -m graph_loader.mock_data_loader for mock data)

# 5. Validate the live graph: node counts by label, relationship counts by
#    type, disconnected nodes, sample causal paths to the core KPIs,
#    evidence-linked causal chains, and a YAML-vs-Neo4j count cross-check.
#    Exits non-zero on any failure.
python -m graph_loader.validate_neo4j_graph
```

`load_all` also supports `--generate-cypher-only` (write `cypher/*.cypher` and exit, no DB writes) and, with neither `--generate-cypher-only` nor `--execute`, runs as a safe dry run (YAML validation only).

### Sample Cypher queries

Run these directly in Neo4j Browser or `cypher-shell` (also available, generated, in `cypher/05_validation_queries.cypher`):

```cypher
// Node counts by label
MATCH (n:GraphNode)
RETURN labels(n) AS labels, count(*) AS count
ORDER BY count DESC;

// Relationship counts by type
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS count
ORDER BY count DESC;

// Sample causal paths reaching a core KPI
MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->(kpi:KPI {id: "stockout_rate"})
RETURN [n IN nodes(path) | n.id] AS chain, length(path) AS hops
ORDER BY hops
LIMIT 10;

// Concrete dated evidence for a causal chain (requires mock data loaded)
MATCH (evidence:InstanceRecord)-[:EVIDENCES]->(driver)
MATCH path = (driver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*0..5]->(kpi:KPI {id: "stockout_rate"})
RETURN evidence.id, evidence.date, [n IN nodes(path) | n.id] AS chain
ORDER BY evidence.date DESC
LIMIT 10;
```

See `docs/neo4j_data_model.md` for the full label/relationship taxonomy, ID strategy, constraint/index design, and the Milestone 2 mock-data/GraphRAG-integration details (§10).

### Tests

```bash
pytest -m "not neo4j"   # fast, offline unit tests
pytest -m neo4j         # integration tests against the live instance configured in .env
```

## Contributing

If you wish to extend this project, please keep a clear separation between ontology, graph loading, retrieval logic and downstream RCA.  Contributions that improve test coverage, add support for other graph databases, or integrate advanced causal methods are very welcome.
# Supply-chain-Knowledge-Graph-
