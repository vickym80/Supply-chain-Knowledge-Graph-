# Neo4j Data Model — Supply Chain Causal Knowledge Graph

This document defines the Neo4j-native graph data model produced by converting
`ontology/*.yaml` into Neo4j, and is the canonical reference for the loader
(`graph_loader/`), the Cypher scripts (`cypher/`), and both validators
(`graph_loader/validate_graph.py`, `graph_loader/validate_neo4j_graph.py`).

The single source of truth in code is `graph_loader/schema_taxonomy.py` —
this document mirrors it; if the two ever disagree, the code wins and this
file should be updated to match.

## 1. YAML Inventory & Mapping

| File | Loaded into Neo4j? | Produces |
|---|---|---|
| `ontology/nodes.yaml` | Yes | 42 concept/master-data nodes: `KPI` (6), `SKU` (2), `DistributionCenter` (2), `Supplier` (3), `CausalDriver` (11), `IntermediateFactor` (5), `Intervention` (8), `GoldTable` (5) |
| `ontology/edges.yaml` | Yes | 42 relationships: business (`SUPPLIED_BY`, `STORED_AT`, `SHIPS_TO`, `SUPPLIES_TO`), causal (`CAUSES`, `CONTRIBUTES_TO`), `MITIGATES` |
| `ontology/risk_taxonomy.yaml` | Yes (nodes only) | 5 `RiskNode` subtype nodes (`GeopoliticalRisk`, `SupplyRisk`, `DemandRisk`, `LogisticsRisk`, `ComplianceRequirement`) |
| `ontology/logistics_network.yaml` | Yes (nodes only) | 8 nodes: `Carrier` (3), `Port` (3), `TransportLane` (2) |
| `ontology/kpi_definitions.yaml` | No | KPI formula/threshold/target metadata — richer than the `KPI` nodes above; consumed directly by `graphrag_service`/`rca_agent`, not loaded as graph properties in this milestone |
| `ontology/feature_mapping.yaml` | No | Feature → gold-table/column lineage; consumed by `rca_agent`, not graph-loaded |
| `ontology/intervention_mapping.yaml` | No | Driver → intervention mapping with approval/impact metadata; consumed by `recommendation_agent`, not graph-loaded |
| `ontology/metadata.yaml` | No | Ontology version manifest (documentation only) |
| `ontology/validation_rules.yaml` | No | Human-readable description of the rules `validate_graph.py` enforces |

**Known, documented gaps** (not defects introduced by this conversion — pre-existing ontology sparsity, out of scope for this milestone):
- `GoldTable` nodes have no lineage edges to `CausalDriver`/`Feature` (that lineage lives only in `feature_mapping.yaml`, not yet graph-loaded).
- `risk_taxonomy.yaml`'s file comment claims "amplification edges" to `CausalDriver` nodes exist — they do not, anywhere in the repo. `RiskNode` subtypes are loaded but disconnected.
- `logistics_network.yaml`'s `TransportLane` nodes store `origin_port`/`destination_dc` as flat string properties, not graph edges — `Carrier`/`Port`/`TransportLane` are loaded but disconnected from `Supplier`/`DistributionCenter`.
- `IntermediateFactor` node `excess_inventory` and KPI nodes `perfect_order_rate`/`supplier_otd` have no causal edges pointing to/from them in `edges.yaml`.
- `ontology/metadata.yaml` declares `node_count: 52, edge_count: 47`; the actual current totals are 55 nodes / 42 edges (`validate_neo4j_graph.py` cross-checks the *live* graph against the YAML source directly, not against this stale manifest).

`graph_loader/validate_neo4j_graph.py` reports all of the above as informational (disconnected-node listing), not as hard failures — a "loading validator" verifies the conversion was faithful (counts match, causal paths reach core KPIs), not that the underlying ontology content is fully connected.

## 2. Label Taxonomy

Every node written to Neo4j carries a generic **`GraphNode`** label (the
Neo4j-native successor to the ontology's earlier `OntologyNode` convention)
in addition to its specific type label(s), so cross-cutting queries (id
uniqueness, full-text search, "all nodes") don't need to enumerate every
concrete label.

**Concept / ontology labels** — abstract causal-graph concepts:
`KPI`, `CausalDriver`, `CausalMediator` (secondary label applied to nodes
whose YAML `label` is `IntermediateFactor`), `Intervention`, `RiskNode`
(secondary label for the 5 risk subtypes), `GoldTable`.

**Business master-data labels** — concrete supply-chain entities:
`SKU` (the Material equivalent), `DistributionCenter` (the Plant
equivalent), `Supplier`. `Customer` is reserved for Milestone 2 (mock
instance data) and does not exist yet.

**Logistics topology labels** (loaded, currently disconnected — see §1):
`Carrier`, `Port`, `TransportLane`.

Full label set per YAML `label` value (`graph_loader/schema_taxonomy.LABEL_HIERARCHY`):

| YAML `label` property | Neo4j labels applied |
|---|---|
| `KPI` | `GraphNode`, `KPI` |
| `SKU` | `GraphNode`, `SKU` |
| `DistributionCenter` | `GraphNode`, `DistributionCenter` |
| `Supplier` | `GraphNode`, `Supplier` |
| `CausalDriver` | `GraphNode`, `CausalDriver` |
| `IntermediateFactor` | `GraphNode`, `CausalMediator`, `IntermediateFactor` |
| `Intervention` | `GraphNode`, `Intervention` |
| `GoldTable` | `GraphNode`, `GoldTable` |
| `GeopoliticalRisk` / `SupplyRisk` / `DemandRisk` / `LogisticsRisk` / `ComplianceRequirement` | `GraphNode`, `RiskNode`, `<own label>` |
| `Carrier` / `Port` / `TransportLane` | `GraphNode`, `<own label>` |

**Important modeling rule** (carried forward for Milestone 2): do not
overload the same node as both a concept and an observed business event.
`stockout_rate` is a `KPI` concept; a dated measured value must be
represented as a separate `KPIObservation` instance node, not as a
property mutation on the `KPI` node itself.

## 3. Relationship Taxonomy

**Causal / ontology relationships**: `CAUSES`, `CONTRIBUTES_TO` (used in
current data), `MEDIATES`, `AMPLIFIES` (approved for future use, not yet
present in any edge), `MITIGATES` (`Intervention` → `CausalDriver`/`IntermediateFactor`).

**Business / structural relationships**: `SUPPLIED_BY`, `STORED_AT`,
`SHIPS_TO`, `SUPPLIES_TO`.

**Reserved for Milestone 2** (not used, not approved yet — will be added
to the taxonomy alongside the mock-data work): `FOR_SKU`, `AT_DC`,
`FROM_SUPPLIER`, `TO_CUSTOMER`, `OBSERVES_KPI`, `EVIDENCES`.

## 4. Required Properties by Label

Derived from what every existing node of that label already defines (so
validation passes against current data without needing ontology edits):

| Label | Required properties |
|---|---|
| `KPI` | `id, label, name, description, directionality` |
| `SKU` | `id, label, name, description, category` |
| `DistributionCenter` | `id, label, name, description, region, country` |
| `Supplier` | `id, label, name, description, tier, country_of_origin` |
| `CausalDriver` | `id, label, name, description, domain, rca_relevance` |
| `IntermediateFactor` | `id, label, name, description` |
| `Intervention` | `id, label, name, description, action_owner, approval_required, lead_time_days` |
| `GoldTable` | `id, label, name, description, catalog, schema, grain` |
| `GeopoliticalRisk` / `SupplyRisk` / `DemandRisk` / `LogisticsRisk` / `ComplianceRequirement` | `id, label, name, description, risk_category` |
| `Carrier` | `id, label, name, mode, reliability_score` |
| `Port` | `id, label, name, country, risk_level, avg_dwell_days` |
| `TransportLane` | `id, label, name, origin_port, destination_dc, avg_transit_days, mode, is_primary` |

## 5. ID Strategy

- **Nodes** keep their existing YAML `id` as the stable natural key — no
  UUIDs, no synthetic ids. Re-running the loader with the same YAML
  produces the same node ids every time.
- **Relationships** get a new deterministic id:
  `relationship_id = f"{source}::{type}::{target}"`
  (`graph_loader/schema_taxonomy.relationship_id`), set as the MERGE key
  in the relationship pattern itself:
  `MERGE (s)-[r:CAUSES {id: $relationship_id}]->(t)`. This makes
  re-running idempotent and gives YAML validation a natural way to detect
  duplicate edge definitions before they ever reach Neo4j.
- Future instance/evidence edges (Milestone 2) should extend the id with
  additional context, e.g.
  `inventory_snapshot::sku_1001::dc_east::2026-06-10::EVIDENCES::low_dc_inventory`.

## 6. Constraint & Index Strategy

```cypher
CREATE CONSTRAINT graph_node_id_unique IF NOT EXISTS
FOR (n:GraphNode) REQUIRE n.id IS UNIQUE;

CREATE INDEX graph_node_label_idx IF NOT EXISTS FOR (n:GraphNode) ON (n.label);
CREATE INDEX graph_node_name_idx IF NOT EXISTS FOR (n:GraphNode) ON (n.name);
CREATE INDEX graph_node_ontology_version_idx IF NOT EXISTS FOR (n:GraphNode) ON (n.ontology_version);

CREATE FULLTEXT INDEX entity_name_fts IF NOT EXISTS
FOR (n:GraphNode) ON EACH [n.name, n.description];
```

Plus a per-label `.id` range index for every label in
`schema_taxonomy.INDEXED_LABELS` (`KPI`, `SKU`, `DistributionCenter`,
`Supplier`, `CausalDriver`, `CausalMediator`, `Intervention`, `GoldTable`,
`RiskNode`, `Carrier`, `Port`, `TransportLane`) for fast label-scoped
lookups. The full, generated statement list is committed at
`cypher/00_constraints.cypher` — regenerate it with
`python -m graph_loader.generate_cypher` after any schema change.

## 7. Ontology Versioning / Metadata Strategy

Every MERGEd node and relationship gets three operational metadata
properties in addition to its YAML-defined properties:

- `ontology_version` — e.g. `"2.0.0"`, from `config.settings.Settings.ontology_version`.
- `source_file` — the YAML filename the record came from (e.g. `"nodes.yaml"`, `"edges.yaml"`).
- `updated_at` — a Neo4j `datetime()` set on every load (last-touched timestamp).

## 8. Example Cypher

See `cypher/05_validation_queries.cypher` for the exact, committed versions.

```cypher
// Node counts by label
MATCH (n:GraphNode)
RETURN labels(n) AS labels, count(*) AS count
ORDER BY count DESC;

// Relationship counts by type
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS count
ORDER BY count DESC;

// Disconnected nodes (informational — see the known-gaps list in §1)
MATCH (n:GraphNode)
WHERE NOT (n)--()
RETURN labels(n) AS labels, n.id AS id;

// Sample causal paths reaching each core KPI
MATCH p = (:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->(kpi:KPI)
WHERE kpi.id IN ["stockout_rate", "fill_rate", "otifd", "days_of_supply"]
RETURN kpi.id AS kpi_id, [n IN nodes(p) | n.id] AS chain, length(p) AS hops
ORDER BY kpi_id, hops
LIMIT 25;
```

## 9. Migration Note

If this Neo4j instance was ever seeded by an earlier version of the
loader (which used the base label `OntologyNode` instead of `GraphNode`),
run this one-time cleanup before loading under the new model, to avoid two
parallel, disconnected label schemes coexisting in the same database:

```cypher
MATCH (n:OntologyNode) DETACH DELETE n;
```

This repository's own load was verified against a freshly empty instance
(zero pre-existing labels/nodes), so this cleanup was not required here —
included for anyone reusing this loader against an instance that already
ran the pre-conversion code.

## 10. Milestone 2 — Mock Instance Data & GraphRAG Integration (Implemented)

### Mock instance data

`graph_loader/mock_data_generator.py` deterministically generates exactly
100 entries per instance label — `Customer`, `PurchaseOrder`,
`InventorySnapshot`, `DemandForecastSnapshot`, `Shipment`,
`KPIObservation` — seeded and date-windowed (2026-05-01 → 2026-06-30) so
re-running it produces byte-identical YAML. Output is written to
`ontology/mock_data/instance_nodes.yaml` / `instance_edges.yaml`, loaded
by the same MERGE-based `neo4j_loader.load_nodes`/`load_edges` functions
used for the core ontology (via `graph_loader/mock_data_loader.py`), and
has committed, reviewable Cypher at `cypher/03_load_mock_instance_nodes.cypher`
/ `04_load_mock_instance_edges.cypher`.

Regenerate with `python -m graph_loader.mock_data_generator`.

**Instance labels and required properties** (added to `LABEL_HIERARCHY`/
`REQUIRED_PROPERTIES_BY_LABEL` in `schema_taxonomy.py`; `PurchaseOrder`,
`InventorySnapshot`, `DemandForecastSnapshot`, `Shipment`, `KPIObservation`
additionally carry a secondary `InstanceRecord` label for cross-type
evidence queries):

| Label | Key properties |
|---|---|
| `Customer` | region, channel, tier |
| `PurchaseOrder` | sku_id, supplier_id, dc_id, order/promised/actual dates, delay_days, status |
| `InventorySnapshot` | sku_id, dc_id, date, on_hand_units, safety_stock_units, inventory_cover_days, is_below_safety_stock |
| `DemandForecastSnapshot` | sku_id, dc_id, date, forecast_units, actual_demand_units, forecast_error_pct, bias_direction, promotion_flag |
| `Shipment` | sku_id, dc_id, customer_id, promised/actual delivery dates, otif_flag, perfect_order_flag |
| `KPIObservation` | kpi_id, sku_id, dc_id, date, value, threshold_breached |

**Structural relationships** (added to `APPROVED_RELATIONSHIP_TYPES`):
`FOR_SKU`, `AT_DC`, `FROM_SUPPLIER`, `TO_CUSTOMER` wire instance nodes to
the existing `SKU`/`DistributionCenter`/`Supplier`/`Customer` nodes;
`OBSERVES_KPI` wires a `KPIObservation` to its `KPI`.

**Evidence relationships**: `EVIDENCES` links a `PurchaseOrder`,
`InventorySnapshot`, or `DemandForecastSnapshot` to the `CausalDriver`/
`IntermediateFactor` it manifests — only when the record crosses a real
threshold (e.g. a `PurchaseOrder` delayed ≥4 days, an `InventorySnapshot`
below safety stock), not on every record. `EVIDENCES` properties:
`evidence_type`, `observed_value`, `threshold_value`, `severity`,
`confidence`, `date`, `source_table`, `source_record_id`. `delay_reason`
on a delayed `PurchaseOrder` is literally the `CausalDriver` id it
evidences (`supplier_lead_time_delay`, `port_congestion`, `customs_delay`,
`carrier_capacity_constraint`, `component_shortage`), so evidence linkage
requires no separate lookup table.

Example query — dated evidence for the stockout causal chain:
```cypher
MATCH (evidence:InstanceRecord)-[:EVIDENCES]->(driver)
MATCH path = (driver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*0..5]->(kpi:KPI {id: "stockout_rate"})
RETURN evidence.id, evidence.date, [n IN nodes(path) | n.id] AS chain
ORDER BY evidence.date DESC LIMIT 10;
```
`graph_loader/validate_neo4j_graph.py::check_evidence_linked_chains` runs
this pattern for all 4 core KPIs and fails validation if none has any
evidence-linked chain.

Loaded totals (current generation): 600 mock nodes, 1373 mock edges (73
`EVIDENCES`, the rest structural) — combined with the core ontology, the
live graph has 655 nodes / 1415 relationships, all idempotently reloadable.

### GraphRAG runtime integration

`graphrag_service/cypher_templates.py` converted `CAUSAL_PATH_QUERY`,
`FULL_CAUSAL_PATH_QUERY`, `KPI_DRIVERS_QUERY`, `TEMPORAL_VALIDITY_QUERY`
from string constants into `build_*_query(max_depth)` functions — Cypher
does not allow a parameter inside a variable-length relationship bound
(`*1..$max_depth` is a syntax error), so each builder validates/clamps
the requested depth (`MIN_DEPTH=1`, `MAX_DEPTH=10`) and interpolates it as
a literal integer; every other value stays a bound `$parameter`. All four
now traverse the same `CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES` edge set
(`CAUSAL_EDGE_TYPES`), matching `path_retriever.VALID_CAUSAL_EDGE_TYPES`
so NetworkX- and Neo4j-sourced paths in `hybrid_retriever.py` traverse
identical logical edges. `TEMPORAL_VALIDITY_QUERY` additionally gained
`MEDIATES` and a `$limit` parameter (previously hardcoded `LIMIT 10`).
`ONTOLOGY_STATS_QUERY`/`ALL_NODES_QUERY`/`ALL_EDGES_QUERY` were updated
from the old `OntologyNode` label to `GraphNode`.

`graphrag_service/main.py` gained an `lru_cache`d `_get_neo4j_client()`
factory (closed on app shutdown) that builds a `Neo4jClient` from
`config.settings` and falls back to `None` — logged, not raised — if
construction or `health_check()` fails, so the service degrades to
NetworkX-only rather than crashing if Neo4j is briefly unavailable. Both
`post_retrieve_rca_context` and `post_rca_query` now source candidate
paths via `hybrid_retriever.retrieve_paths(G, kpi, ..., neo4j_client=_get_neo4j_client())`
instead of calling `path_retriever.find_causal_paths` directly — Neo4j is
the active backend, NetworkX is the always-available fallback, matching
`hybrid_retriever`'s existing merge/dedupe/rank design. Verified live: the
`/v1/rca/query` lifecycle now reports
`"method": "hybrid_retrieval(networkx+neo4j) + 6signal_scorer"`, and
server logs show the literal Cypher (`MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->...`)
executing against the live instance on every request.

### Neo4j as the only graph data source (post-Milestone-2 update)

The paragraph above still describes `retrieve_paths`'s live Cypher
*query* (Source 2) correctly — it still soft-fails to `None`/skipped if
Neo4j is briefly unreachable mid-request. What changed is where the
in-memory graph `G` itself — the one NetworkX DFS (Source 1) traverses —
comes from. Previously `main._get_graph()` called
`graph_loader.networkx_loader.build_graph(ontology_dir/"nodes.yaml",
ontology_dir/"edges.yaml")`, reading local YAML directly. There is no
longer any code path in `graphrag_service` that reads ontology YAML at
runtime: `_get_graph()` now calls the new
`graphrag_service.neo4j_retriever.fetch_ontology_graph(client)`, which
queries live Neo4j via two new parameterized templates in
`cypher_templates.py` — `ONTOLOGY_GRAPH_NODES_QUERY` /
`ONTOLOGY_GRAPH_EDGES_QUERY` (these replaced the previously-unused
`ALL_NODES_QUERY`/`ALL_EDGES_QUERY` dead code) — filtered by the
`source_file` metadata property every loader stamps, so the resulting
graph is identically scoped to the old YAML-based one (42 nodes / 42
edges from `nodes.yaml`/`edges.yaml`; the Milestone 2 mock instance data
and the `risk_taxonomy.yaml`/`logistics_network.yaml` extension nodes
remain out of scope for this graph, unchanged from before).

Practical consequences:
- `_get_neo4j_client()` is now called *before* `_get_graph()` in
  `lifespan()`, since the graph is fetched from it.
- If Neo4j is unreachable at startup, `_get_graph()` raises
  `RuntimeError` and the app fails to start — there is intentionally no
  silent substitution of stale local YAML data.
- `/v1/graph/nodes`, `/v1/graph/edges`, and `/v1/settings/ontology-info`
  are therefore also now live-Neo4j-backed (they all read the same
  cached `G`), not just the RCA retrieval/scoring pipeline.
- Neo4j driver temporal properties (`updated_at`, set via Cypher
  `datetime()`) are converted to ISO-8601 strings when the graph is
  built (`neo4j_retriever._jsonable()`), since `neo4j.time.DateTime`
  objects aren't JSON-serializable by FastAPI's default encoder.
- `tests/integration/test_graphrag_api.py` now requires a live Neo4j
  instance (`pytestmark = pytest.mark.neo4j`) since it exercises the
  real app, which can no longer start without one.
