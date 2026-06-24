# Supply Chain Causal Knowledge Graph and GraphRAG

This repository contains a reference implementation for a causal knowledge graph and a Graph‑based Retrieval‑Augmented Generation (GraphRAG) service to support root cause analysis (RCA) in supply‑chain operations.  The goal of this project is to provide a well‑structured starting point for building a platform that can explain why key performance indicators (KPIs) change by traversing causal relationships in a knowledge graph, retrieving relevant data features and interventions, and handing this context to downstream RCA and recommendation engines.

The implementation is organised into several top‑level packages:

- **docs/** – Markdown documents that describe the architecture, ontology design, graph retrieval workflow, RCA agent design, API contracts and an implementation roadmap.
- **ontology/** – YAML files defining the ontology nodes, edges and mappings between causal drivers, KPIs, data features and interventions.  These files are loaded into a graph database or in‑memory graph.
- **graph_loader/** – Scripts to load the ontology into a graph (e.g. Neo4j or a NetworkX graph) and validate its consistency.  This package also contains a minimal `neo4j_client.py` stub to illustrate how to connect to Neo4j.
- **graphrag_service/** – A FastAPI application implementing the GraphRAG retrieval APIs.  It resolves user intents, selects seed nodes, traverses the graph to find causal paths, scores and packs them into a structured RCA context.
- **rca_agent/** – A set of modules to orchestrate baseline and causal RCA given the context returned by GraphRAG.  These modules are mostly placeholders; the real implementation will need to connect to Databricks or another data source and run models such as DoWhy/EconML.
- **recommendation_agent/** – Modules to map validated root causes to actionable interventions and rank them based on feasibility and impact.
- **tests/** – Unit and integration tests to exercise the key pieces of the system.  Currently these are simple placeholders to illustrate how tests might be organised.

This repository is not production ready.  It is intended as a scaffold to help teams get started quickly.  Many components are deliberately left as stubs or simple examples, and additional hardening (security, authentication, error handling) should be added before deploying in a real environment.

## Getting Started

1. Install the required dependencies.  For local development you can install `fastapi`, `pydantic`, `networkx` and `uvicorn` using pip:

   ```bash
   pip install fastapi pydantic uvicorn networkx
   ```

2. Explore the ontology files under `ontology/`.  These YAML files define the node and edge types, KPI definitions, feature mappings and intervention mappings.  Modify them to reflect your actual supply‑chain domain.

3. Run the graph loader to create an in‑memory graph:

   ```bash
   python -m graph_loader.networkx_loader
   ```

   This script reads the ontology YAML files and builds a `networkx.DiGraph`.  In a real deployment you would instead use `graph_loader.load_graph` to populate a Neo4j database.

4. Start the GraphRAG service:

   ```bash
   uvicorn graphrag_service.main:app --reload
   ```

   The service exposes a few API endpoints under `/resolve-context` and `/retrieve-rca-context`.  These endpoints parse a user query and return relevant causal paths.  See `docs/api_contracts.md` for details.

5. Review the `rca_agent` and `recommendation_agent` packages.  These are skeleton modules that illustrate how RCA and recommendations might be orchestrated.  They will need to be extended to fetch real data and run actual models.

## Contributing

If you wish to extend this project, please keep a clear separation between ontology, graph loading, retrieval logic and downstream RCA.  Contributions that improve test coverage, add support for other graph databases, or integrate advanced causal methods are very welcome.
# Supply-chain-Knowledge-Graph-
