# GraphRAG Workflow

This document describes how the Graph‑based Retrieval‑Augmented Generation (GraphRAG) service processes a user query to retrieve relevant causal context from the knowledge graph.  The workflow is broken into discrete stages that can be implemented independently.

## 1. Query Understanding

When the GraphRAG service receives a query (typically via a command centre chatbot), it first performs natural language processing to extract structured information.  Key tasks include:

* **Intent classification** – determine whether the user wants a KPI explanation, a causal RCA, a recommendation or another type of response.
* **Entity extraction** – identify names or aliases of business entities (SKU, supplier, distribution centre), metrics, time windows and potential drivers mentioned in the query.
* **KPI resolution** – map colloquial terms (“OOS”, “fill rate”, “availability”) to canonical KPI identifiers defined in the ontology.

For example:

```
Query: "Why did stockout rate increase for SKU_1001 in DC_EAST over the last 7 days?"

→ Intent: causal_rca
→ Target KPI: stockout_rate
→ Entities: sku_id=SKU_1001, dc_id=DC_EAST
→ Time window: last_7_days
```

This step can be implemented with a combination of rule‑based parsing, embedding similarity search against graph labels, and an LLM for classification.

## 2. Seed Node Selection

Based on the resolved context, the service selects seed nodes in the graph from which to start traversal.  Typical seed nodes include:

* The KPI node (e.g. `stockout_rate`)
* The business context nodes (e.g. `SKU_1001`, `DC_EAST`)
* An optional `TimeWindow` node representing the selected period

Choosing appropriate seeds helps narrow the traversal to relevant subgraphs.  If the query is ambiguous (e.g. missing SKU or distribution centre), the service may ask the user to clarify or use defaults (such as all SKUs or a specific region).

## 3. Graph Traversal

The next step is to traverse the graph to find causal paths from drivers to the target KPI.  Traversal rules include:

* Walk through `CAUSES`, `CONTRIBUTES_TO` and `MEDIATES` relationships up to a configurable maximum depth (e.g. 5 hops).
* Prefer paths where all edges are validated (i.e. `is_validated=true`) or have high confidence.
* Restrict the traversal to relevant contexts (e.g. paths associated with the selected SKU or distribution centre via `APPLIES_TO`, `RELEVANT_TO` relationships).

The traversal can be implemented either using Cypher queries against Neo4j or using a library like NetworkX.  In this repository, the `path_retriever.py` module uses NetworkX for demonstration.

## 4. Path Scoring

Once candidate paths are found, they must be scored to identify which ones are most useful for RCA.  A simple scoring function might be:

```
score = 0.30 * entity_match_score
      + 0.25 * causal_confidence_score
      + 0.15 * recency_score
      + 0.15 * KPI_relevance_score
      + 0.10 * data_availability_score
      + 0.05 * path_simplicity_score
```

Where:

* **entity_match_score** – how well the path matches the selected SKU, DC, category, region, etc.
* **causal_confidence_score** – average of edge confidences along the path.
* **recency_score** – whether related events or observations fall within the selected time window.
* **KPI_relevance_score** – how directly connected the path is to the target KPI.
* **data_availability_score** – whether the required features are available in the Gold layer.
* **path_simplicity_score** – penalise overly long or complex paths.

The `path_scorer.py` module provides a skeleton for this scoring function.  Scoring parameters can be tuned based on user feedback and performance.

## 5. Context Packing

After scoring, the top N paths (where N is configurable, typically 3–5) are assembled into a structured context object.  Each path includes:

* **path_text** – a human‑readable string summarising the causal chain (e.g. `Supplier Lead Time Delay → Inbound Delay → Low DC Inventory → Stockout Rate`).
* **causal_edges** – a list of edges with metadata (source, target, relationship, confidence, lag).
* **candidate_treatments** – potential treatment variables derived from the path (e.g. `supplier_lead_time_delay_days`, `inbound_delay_hours`).
* **candidate_confounders** – variables that could confound the relationship between treatment and outcome.
* **mediators** – intermediate variables that mediate the causal effect.
* **required_features** – features needed to compute drivers, mediators and KPI observations.
* **gold_tables** – the Gold layer tables containing the required features.
* **recommended_causal_methods** – a list of causal inference methods appropriate for the path (e.g. DoWhy backdoor adjustment).
* **linked_interventions** – interventions that could mitigate the drivers on the path.

This context object is returned by the GraphRAG API and used by the RCA and recommendation agents.

## 6. API Endpoints

The GraphRAG service exposes two primary endpoints:

### 6.1 POST /resolve-context

Accepts a raw user query and returns a parsed context object including intent, KPI, entities and time window.  The input and output formats are defined in `docs/api_contracts.md`.

### 6.2 POST /retrieve-rca-context

Accepts a structured request containing KPI, entities and time window and returns a list of ranked causal paths and associated context.  The structure of the response is also defined in `docs/api_contracts.md`.

Additional endpoints can be added as needed (e.g. `/retrieve-interventions` to fetch interventions for specific root causes).

## 7. Extending GraphRAG

The current implementation uses simple parsing and an in‑memory graph.  To extend GraphRAG for production use:

* **Replace NetworkX** with a Neo4j driver and implement traversal via Cypher queries.  The `cypher_templates.py` file contains example query templates.
* **Improve entity resolution** by incorporating an embedding model or external synonym dictionaries.
* **Add caching** to avoid recomputing paths for repeated queries.
* **Support multi‑modal context** by including unstructured documents (e.g. SOPs, maintenance logs) indexed via a vector store alongside the graph.
* **Enhance scoring** by incorporating feedback from prior RCAs and user interactions.

GraphRAG forms the backbone of an explainable RCA system.  Keeping the retrieval logic separate from the causal modelling and recommendation layers simplifies maintenance and allows each layer to be enhanced independently.