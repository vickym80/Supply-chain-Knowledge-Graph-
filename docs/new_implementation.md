# Neo4j Ontology-to-Graph Implementation Plan

## 1. Primary Objective

Convert the existing ontology and data already present in the repository, especially the YAML files under `ontology/`, into a Neo4j-native graph data model and deterministic Cypher data-load scripts.

The Neo4j database instance is already running, and the codebase is already connected to it. The immediate goal is not to redesign the full GraphRAG service, but to first create a clean, auditable, and validated Neo4j graph from the existing ontology/data.

## 2. Scope Correction

The original Claude Code plan is directionally correct, but it is too broad for the first implementation milestone. It combines ontology conversion, mock data generation, GraphRAG runtime integration, validation, and test expansion in a single pass.

For better implementation control, the work should be phased as follows:

1. Convert existing YAML ontology/data into a Neo4j graph model.
2. Generate deterministic Cypher load scripts.
3. Load and validate the ontology graph in Neo4j.
4. Add minimal mock instance data only after the ontology graph is validated.
5. Integrate Neo4j into GraphRAG retrieval only after the graph model is stable.

## 3. Current Repository Assumptions

Based on the provided plan, the repository already contains:

- `ontology/nodes.yaml`
- `ontology/edges.yaml`
- `graph_loader/neo4j_loader.py`
- `graph_loader/neo4j_client.py`
- `graphrag_service/main.py`
- `graphrag_service/neo4j_retriever.py`
- `graphrag_service/hybrid_retriever.py`
- `graphrag_service/cypher_templates.py`
- Existing ontology with approximately 42 node definitions and 42 relationship definitions
- Existing ontology concepts such as KPIs, SKUs, Distribution Centers, Suppliers, Causal Drivers, Intermediate Factors, Interventions, and Gold Tables

Claude Code should verify these assumptions directly from the repository before making changes.

## 4. Implementation Phases

### Phase 1: Repository and YAML Inventory

Claude Code must first inspect the repository and inventory all existing ontology and data YAML files.

Tasks:

- Identify all YAML files under `ontology/`.
- Identify node definitions, labels, IDs, and properties.
- Identify relationship definitions, relationship types, source IDs, target IDs, and properties.
- Identify feature mappings, KPI mappings, causal drivers, intermediate factors, interventions, and gold-table references.
- Detect duplicate node IDs.
- Detect duplicate relationship definitions.
- Detect missing source or target node references.
- Detect relationship types that are not part of the approved ontology.

Expected output:

- A clear mapping of existing YAML files to Neo4j entities.
- A list of ontology labels and relationship types.
- A list of gaps that must be resolved before loading.

### Phase 2: Neo4j Data Model Definition

Define a clear Neo4j-native data model before writing loaders or adding mock data.

Create a new document:

```text
/docs/neo4j_data_model.md
```

This document should include:

- Label taxonomy
- Relationship taxonomy
- Required properties by label
- Required properties by relationship type
- ID strategy
- Constraint strategy
- Index strategy
- Ontology versioning strategy
- Difference between ontology/concept nodes and business instance nodes
- Example Cypher queries for traversal and validation

Recommended high-level label separation:

```text
Ontology / Concept Labels
- KPI
- CausalDriver
- IntermediateFactor
- Intervention
- RiskNode
- GoldTable
- Feature or DataFeature, if feature mappings exist

Business Master Data Labels
- SKU or Material
- Plant
- DistributionCenter
- Supplier
- Customer, if required
- ProductCategory, if already present
- Region, if already present

Business Instance / Evidence Labels
- PurchaseOrder
- Shipment
- InventorySnapshot
- DemandForecastSnapshot
- KPIObservation
- ShortageEvent, if needed
- StockoutEvent, if needed
```

Recommended core relationship taxonomy:

```text
Causal / Ontology Relationships
- CAUSES
- CONTRIBUTES_TO
- MEDIATES
- AMPLIFIES
- MITIGATES
- MEASURED_BY
- DERIVED_FROM
- SOURCED_FROM_TABLE

Business / Instance Relationships
- FOR_SKU or FOR_MATERIAL
- AT_PLANT
- AT_DC
- FROM_SUPPLIER
- TO_CUSTOMER
- OBSERVES_KPI
- EVIDENCES
```

Important modeling rule:

Do not overload the same node as both a concept and an observed business event. For example, `stockout_rate` should be a KPI concept, while a dated measured value should be represented as a `KPIObservation`.

### Phase 3: Cypher Script Generation

Cypher scripts should be created as first-class implementation artifacts, not hidden only inside Python loader logic.

Create a dedicated folder such as:

```text
/cypher/
```

Recommended scripts:

```text
cypher/00_constraints.cypher
cypher/01_load_ontology_nodes.cypher
cypher/02_load_ontology_edges.cypher
cypher/03_load_mock_instance_nodes.cypher
cypher/04_load_mock_instance_edges.cypher
cypher/05_validation_queries.cypher
```

For the first milestone, only the following are mandatory:

```text
cypher/00_constraints.cypher
cypher/01_load_ontology_nodes.cypher
cypher/02_load_ontology_edges.cypher
cypher/05_validation_queries.cypher
```

Mock data scripts should only be added after the existing ontology graph is converted and validated.

### Phase 4: Constraint and Index Design

At minimum, add a generic graph-node label and stable ID constraint.

Example:

```cypher
CREATE CONSTRAINT graph_node_id_unique IF NOT EXISTS
FOR (n:GraphNode)
REQUIRE n.id IS UNIQUE;
```

Recommended indexes:

```cypher
CREATE INDEX graph_node_label_idx IF NOT EXISTS
FOR (n:GraphNode)
ON (n.label);

CREATE INDEX graph_node_name_idx IF NOT EXISTS
FOR (n:GraphNode)
ON (n.name);

CREATE INDEX graph_node_ontology_version_idx IF NOT EXISTS
FOR (n:GraphNode)
ON (n.ontology_version);
```

For instance data added later, date-bearing labels should have date indexes, for example:

```cypher
CREATE INDEX kpi_observation_date_idx IF NOT EXISTS
FOR (n:KPIObservation)
ON (n.date);
```

### Phase 5: Idempotent Ontology Node Loading

Ontology nodes should be loaded using `MERGE` with stable IDs.

Recommended pattern:

```cypher
MERGE (n:GraphNode:KPI {id: $id})
SET n += $properties,
    n.ontology_version = $ontology_version,
    n.source_file = $source_file,
    n.updated_at = datetime();
```

Rules:

- Never hardcode credentials.
- Use `.env` or existing settings.
- Use stable IDs from YAML.
- Preserve existing ontology properties.
- Add operational metadata such as `ontology_version`, `source_file`, and `updated_at`.
- Ensure re-running the loader does not create duplicates.

### Phase 6: Idempotent Ontology Relationship Loading

Relationships should also be loaded with stable source and target references.

Recommended pattern:

```cypher
MATCH (s:GraphNode {id: $source})
MATCH (t:GraphNode {id: $target})
MERGE (s)-[r:CAUSES {id: $relationship_id}]->(t)
SET r += $properties,
    r.ontology_version = $ontology_version,
    r.source_file = $source_file,
    r.updated_at = datetime();
```

Relationship ID strategy:

For ontology edges, a deterministic ID can be generated using:

```text
source_id + relationship_type + target_id
```

For instance or evidence edges added later, include additional context such as date, event ID, scenario ID, or source record ID.

Example:

```text
inventory_snapshot::sku_1001::dc_east::2026-06-10::EVIDENCES::low_dc_inventory
```

### Phase 7: YAML Validation

Before loading into Neo4j, add or update YAML validation.

Validation must check:

- Duplicate node IDs
- Duplicate relationship IDs, if explicit IDs exist
- Missing source node references
- Missing target node references
- Invalid labels
- Invalid relationship types
- Required properties missing by label
- Empty or malformed YAML files

Validation should exit with a non-zero code if any critical error is found.

Recommended command:

```bash
python -m graph_loader.validate_graph
```

### Phase 8: Live Neo4j Validation

Add a live validation script:

```text
graph_loader/validate_neo4j_graph.py
```

Recommended command:

```bash
python -m graph_loader.validate_neo4j_graph
```

Validation must report:

- Node counts by label
- Relationship counts by type
- Disconnected nodes
- Missing required labels
- Missing required relationship types
- Sample causal paths to core KPIs
- Whether the loaded graph matches the YAML source counts

Recommended validation Cypher examples:

```cypher
MATCH (n:GraphNode)
RETURN labels(n) AS labels, count(*) AS count
ORDER BY count DESC;
```

```cypher
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS count
ORDER BY count DESC;
```

```cypher
MATCH p = (:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->(:KPI)
RETURN p
LIMIT 25;
```

Note: Variable-length Cypher depth must be generated with validated integer interpolation, not with `$max_depth` inside the relationship bound.

Invalid pattern:

```cypher
[:CAUSES|CONTRIBUTES_TO*1..$max_depth]
```

Correct approach:

```cypher
[:CAUSES|CONTRIBUTES_TO*1..5]
```

The value `5` should be generated after clamping and validating the requested depth in application code.

### Phase 9: Loader Entry Points

Create or update a single entry point for loading.

Recommended command:

```bash
python -m graph_loader.load_all
```

Recommended optional modes:

```bash
python -m graph_loader.load_all --ontology-only
python -m graph_loader.load_all --generate-cypher-only
python -m graph_loader.load_all --execute
python -m graph_loader.load_all --strict
```

Recommended behavior:

- Read Neo4j configuration from `.env` / existing settings.
- Run health check before loading.
- Create constraints and indexes first.
- Validate YAML before execution.
- Load ontology nodes.
- Load ontology relationships.
- Optionally generate Cypher files.
- Optionally execute generated Cypher.
- Exit non-zero on critical failures.
- Close the Neo4j client in `finally`.

### Phase 10: Mock Instance Data

Mock data should be added only after the existing ontology graph is converted into Neo4j native graph data models successfully loaded and validated.sample data size of 100 entries per label is required.

Mock data should support the following RCA use cases:

- OOS / stockout analysis
- OTIF / delivery performance analysis
- RLT / lead-time analysis
- Forecast bias analysis
- Inventory shortage analysis

Recommended mock node labels:

```text
Customer
PurchaseOrder
InventorySnapshot
DemandForecastSnapshot
Shipment
KPIObservation
```

Recommended evidence relationship:

```text
EVIDENCES
```

Recommended `EVIDENCES` properties:

```text
evidence_type
observed_value
threshold_value
severity
confidence
date
source_table
source_record_id
```

Example semantic pattern:

```text
(:InventorySnapshot)-[:EVIDENCES]->(:IntermediateFactor {id: 'low_dc_inventory'})
(:IntermediateFactor)-[:CONTRIBUTES_TO]->(:KPI {id: 'stockout_rate'})
(:KPIObservation)-[:OBSERVES_KPI]->(:KPI {id: 'stockout_rate'})
```

### Phase 11: GraphRAG Integration

GraphRAG runtime integration should happen only after the Neo4j graph is validated.

Known issue to fix:

Cypher templates must not use parameterized variable-length relationship bounds such as `*1..$max_depth`.

Recommended approach:

- Add builder functions for Cypher queries.
- Clamp `max_depth` to a safe integer range.
- Interpolate the validated depth into the Cypher string.
- Use Neo4j as the active retrieval backend.
- Keep NetworkX only as fallback.
- Confirm runtime logs show Neo4j / hybrid retrieval, not NetworkX-only retrieval.

## 5. Recommended File Changes

### New Files

```text
docs/neo4j_data_model.md
cypher/00_constraints.cypher
cypher/01_load_ontology_nodes.cypher
cypher/02_load_ontology_edges.cypher
cypher/05_validation_queries.cypher
graph_loader/validate_neo4j_graph.py
```

### Optional Later Files

```text
ontology/mock_data/instance_nodes.yaml
ontology/mock_data/instance_edges.yaml
cypher/03_load_mock_instance_nodes.cypher
cypher/04_load_mock_instance_edges.cypher
graph_loader/mock_data_loader.py
```

### Existing Files Likely Requiring Updates

```text
graph_loader/neo4j_loader.py
graph_loader/neo4j_client.py
graph_loader/validate_graph.py
graph_loader/load_all.py
README.md
graphrag_service/cypher_templates.py
graphrag_service/neo4j_retriever.py
graphrag_service/main.py
```

GraphRAG service files should be changed only after the Neo4j graph is loaded and validated.

## 6. Acceptance Criteria

The implementation is acceptable only when the following are true:

1. Existing ontology YAML files are fully inventoried.
2. Neo4j label and relationship mapping is documented.
3. Cypher scripts are generated and committed as reviewable artifacts.
4. Constraints and indexes are created successfully.
5. Ontology nodes load into Neo4j idempotently.
6. Ontology relationships load into Neo4j idempotently.
7. Re-running the loader does not duplicate nodes or relationships.
8. YAML validation passes.
9. Live Neo4j validation passes.
10. Node counts and relationship counts can be verified from Neo4j Browser or `cypher-shell`.
11. At least one causal path to a core KPI can be queried from Neo4j.
12. Mock data is added only after ontology loading is stable.
13. GraphRAG runtime integration is done only after graph validation.

## 7. Verification Commands

Recommended execution order:

```bash
python -m graph_loader.validate_graph
```

```bash
python -m graph_loader.load_all --ontology-only --execute --strict
```

```bash
python -m graph_loader.validate_neo4j_graph
```

```bash
python -m graph_loader.load_all --ontology-only --execute --strict
```

After the second load, node and relationship counts should remain unchanged.

Optional unit tests:

```bash
pytest -m "not neo4j"
```

Optional live Neo4j integration tests:

```bash
pytest -m neo4j
```