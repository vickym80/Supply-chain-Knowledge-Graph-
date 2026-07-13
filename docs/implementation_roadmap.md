# Implementation Roadmap

> **Status note:** this is the original Week 1–4 MVP roadmap, kept as a historical record. Its "Beyond the MVP" section lists Neo4j integration, DoWhy/EconML causal inference, real data integration, and auth as future work — all four are implemented today. Live-data plumbing, graph auto-refresh, scheduled batch re-estimation, and CI (added afterward) are documented in `docs/causal_reestimation_design.md` and `docs/rca_walkthrough_sku1002_stockout.md`, not here.

This document provides a phased roadmap for implementing the supply‑chain causal knowledge graph and GraphRAG service.  It summarises the major workstreams, their objectives, estimated durations and deliverables.  The roadmap is intended to guide an initial 4‑week sprint to deliver an MVP.

## Week 1: Ontology and Graph Foundation

### Objectives

* Finalise the scope of the minimum viable product (MVP).
* Define the supply‑chain ontology for out‑of‑stock (OOS) root cause analysis.
* Create YAML files describing nodes, edges, KPI definitions, feature mappings and intervention mappings.
* Develop a graph loader to build an in‑memory graph for development and testing.

### Activities

1. Review business requirements and confirm the target KPI (e.g. `stockout_rate`) and drivers to include in the MVP.
2. Draft node and edge definitions in YAML (`ontology/nodes.yaml`, `ontology/edges.yaml`).
3. Define KPI formulas and grains in `kpi_definitions.yaml`.
4. Map features to data columns and tables in `feature_mapping.yaml`.
5. Map drivers to interventions in `intervention_mapping.yaml`.
6. Write a graph loader script (e.g. `graph_loader/networkx_loader.py`) that reads the YAML files and constructs a `networkx.DiGraph`.
7. Write basic validation logic in `graph_loader/validate_graph.py`.

### Deliverables

* Ontology YAML files with at least 50 node definitions and 100 relationships.
* Graph loader script that can build and print a small graph.
* Sample output demonstrating retrieval of a causal path (e.g. supplier delay → inbound delay → low inventory cover → stockout rate).
* Documentation updates in `docs/`.


## Week 2: GraphRAG Retrieval Layer

### Objectives

* Build a FastAPI service to resolve user queries and retrieve relevant causal paths.
* Implement basic entity resolution and graph traversal using the in‑memory graph.
* Implement path scoring and context packing.

### Activities

1. Create a FastAPI application in `graphrag_service/` with endpoints `/resolve-context` and `/retrieve-rca-context`.
2. Implement a simple rule‑based or embedding‑based entity resolver (`entity_resolver.py`).
3. Write a path retriever (`path_retriever.py`) that performs multi‑hop traversal in the graph.
4. Write a path scorer (`path_scorer.py`) with a configurable scoring formula.
5. Write a context packer (`context_packer.py`) to assemble the top paths into the API response format.
6. Define Pydantic models in `schemas.py` to validate input and output structures.
7. Create example Cypher templates in `cypher_templates.py` for eventual use with Neo4j.
8. Write unit tests in `tests/` for entity resolution and path retrieval.

### Deliverables

* GraphRAG FastAPI service that can parse a query and return the top causal paths.
* Working in‑memory graph traversal and path scoring.
* API documentation in `docs/api_contracts.md`.
* Unit tests for key functions.


## Week 3: RCA Agent and Databricks Integration

### Objectives

* Connect GraphRAG context to a placeholder RCA agent.
* Fetch data from the lakehouse (mocked) and perform baseline RCA.
* Lay the groundwork for causal RCA.

### Activities

1. Define the input and output schemas for the RCA agent (`rca_agent/schemas.py`).
2. Implement a basic orchestrator (`rca_agent/rca_orchestrator.py`) to iterate over candidate paths.
3. Create a stub databricks client (`rca_agent/databricks_client.py`) that returns synthetic data for required features.
4. Write a simple baseline RCA module (`rca_agent/baseline_rca.py`) that trains a small model and ranks drivers by SHAP values.
5. Create placeholders for causal RCA methods (`rca_agent/causal_rca.py`) and root cause ranking (`root_cause_ranker.py`).
6. Write integration tests to verify that the RCA agent can accept GraphRAG context and return a ranked list of causes.

### Deliverables

* RCA agent skeleton capable of processing one causal path.
* Baseline RCA output with synthetic data.
* Integration test showing end‑to‑end flow from GraphRAG to RCA.


## Week 4: Explanation, Recommendations and Testing

### Objectives

* Implement the recommendation agent skeleton.
* Develop the LLM explanation template and ensure outputs are grounded and concise.
* Write end‑to‑end tests and prepare a demonstration.

### Activities

1. Implement a simple intervention retriever (`recommendation_agent/intervention_retriever.py`) that maps drivers to interventions.
2. Implement a recommendation ranker (`recommendation_agent/recommendation_ranker.py`) that orders interventions by feasibility and impact.
3. Write a JSON or Markdown template for the LLM to generate explanations based on RCA results.
4. Write tests for the recommendation agent.
5. Conduct end‑to‑end tests covering common OOS scenarios (supplier delay, demand spike, forecast error, logistics delay).
6. Package the repository for handover, including updated docs, test results and a demo script.

### Deliverables

* Recommendation agent skeleton.
* LLM explanation template.
* Full end‑to‑end demonstration of the MVP (e.g. a Jupyter notebook or script).
* Final report summarising achievements, limitations and next steps.


## Beyond the MVP

After the initial four‑week sprint, the following areas can be addressed:

* **Neo4j Integration** – replace the in‑memory graph with a production graph database and refine Cypher queries.
* **Advanced Entity Resolution** – incorporate embeddings, synonyms and fuzzy matching.
* **Causal Inference Methods** – implement DoWhy/EconML pipelines and wrap them with proper error handling and validation.
* **Real Data Integration** – connect to live Gold tables in the lakehouse and handle large volumes efficiently.
* **Authentication and Security** – add identity and access management for the APIs.
* **Monitoring and Logging** – add instrumentation and monitoring for production readiness.

The roadmap should be adapted based on team capacity, data availability and evolving business priorities.