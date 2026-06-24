# Solution Architecture

This document provides a high‑level overview of the proposed solution for building a causal knowledge graph and GraphRAG service to support root cause analysis (RCA) in supply‑chain operations.  The objective is to retrieve relevant causal paths and context from the knowledge graph when a user asks a question about a KPI movement.

## 1. Overview

The solution is designed as a set of modular services that work together to translate a natural language question into a structured root cause analysis.  The core idea is to separate **graph retrieval** from **causal inference** and **recommendation** so that each layer remains focused and maintainable.

At a high level the system flow is as follows:

1. **Command Centre Chatbot** – receives the user’s query and forwards it to the GraphRAG service.
2. **Intent Classifier** – classifies the query into one of several high‑level intents (e.g. `kpi_explanation`, `causal_rca`, `recommendation`).
3. **Entity Resolver** – parses the query to identify the KPI of interest, business entities (SKU, distribution centre, supplier, etc.) and time window.
4. **GraphRAG Retrieval Service** – uses the resolved entities to seed a traversal in the causal knowledge graph.  It returns a small set of ranked causal paths along with associated features, confounders, mediators and interventions.
5. **RCA Agent** – consumes the structured context, fetches data from the lakehouse, runs baseline and causal RCA models, and ranks root causes based on evidence.
6. **Recommendation Agent** – maps validated root causes to actionable interventions, checks feasibility and constraints, and produces a set of recommended actions.
7. **LLM Explanation Layer** – composes a grounded, business‑readable explanation that summarises the root causes, supporting evidence and recommended actions.

The figure below illustrates the conceptual architecture:

```
User → Chatbot → Intent Classifier → Entity Resolver → GraphRAG → RCA Agent → Recommendation Agent → LLM
```

## 2. Causal Knowledge Graph

At the centre of the solution is a **causal knowledge graph** built from a domain‑specific ontology.  The graph encodes not only the relationships between physical entities (e.g. SKUs, suppliers, warehouses) but also causal drivers, intermediate factors, KPI observations, data features and interventions.  Each edge in the graph carries metadata describing the strength and nature of the causal relationship (confidence, lag, evidence type, etc.).

The ontology is broken into six domains:

1. **Business Entities** – physical supply‑chain objects such as SKU, Supplier, DistributionCenter, Region, PurchaseOrder, Shipment, etc.
2. **KPIs** – key performance indicators, their definitions, grains and observations.
3. **Causal Drivers** – candidate root causes (demand spike, forecast error, supplier delay, etc.) and intermediate factors.
4. **Processes** – operational processes such as demand planning, procurement, inbound logistics, warehousing and fulfillment.
5. **Interventions** – recommended actions that mitigate drivers or improve KPIs (expedite PO, increase safety stock, rebalance inventory, etc.).
6. **Data and Models** – mappings from causal concepts to data features, gold tables and causal inference methods.

For the MVP, a simplified ontology is provided under the `ontology/` directory.  Nodes and edges can be loaded into a graph database (e.g. Neo4j) or an in‑memory graph (e.g. NetworkX).

## 3. GraphRAG Service

The GraphRAG service exposes HTTP APIs for resolving a user query and retrieving relevant causal paths.  It performs the following steps:

1. **Resolve Context** – parse the query, classify the intent and identify the KPI, entities and time window.
2. **Select Seed Nodes** – choose the appropriate nodes in the graph (e.g. KPI, SKU, distribution centre) as starting points for traversal.
3. **Traverse Graph** – perform multi‑hop traversal through `CAUSES`, `CONTRIBUTES_TO` and `MEDIATES` relationships to find candidate causal paths.
4. **Score Paths** – rank the paths using a scoring function that considers entity matching, causal confidence, recency, data availability and path simplicity.
5. **Pack Context** – assemble the top paths into a structured JSON object including treatments, confounders, mediators, required features, gold tables and recommended causal methods.

The retrieval logic is implemented in the `graphrag_service/` package.  The service currently uses NetworkX for demonstration purposes, but the same traversal logic can be applied to a Neo4j graph using Cypher templates.

## 4. RCA Agent

The RCA agent consumes the structured context returned by GraphRAG and performs data‑driven validation.  Its responsibilities include:

- Fetching the required features and KPI observations from the lakehouse (not implemented here).
- Running a baseline feature attribution model (e.g. XGBoost with SHAP values) to rank drivers by their explanatory power.
- Running causal inference methods (e.g. DoWhy backdoor adjustment, EconML DML) when the graph provides treatment, outcome and confounder sets.
- Producing a ranked list of root causes along with metric deltas, statistical confidence and recommended actions.

In this repository the `rca_agent/` package provides a skeleton for these operations.  Real data access and modelling would need to be integrated.

## 5. Recommendation Agent

The recommendation agent takes validated root causes and determines what interventions can mitigate the issue.  It maps each driver to interventions defined in the ontology, checks for business constraints and approval requirements, and ranks the interventions by feasibility and impact.  This logic resides in the `recommendation_agent/` package.

## 6. Summary

This architecture separates graph retrieval, causal reasoning and action recommendation into distinct layers.  By doing so it supports scalability and maintainability: the knowledge graph and GraphRAG service can evolve independently of the RCA and recommendation modules, and vice versa.  The key to the solution is a well‑designed causal ontology that encodes the causal mechanisms relevant to supply‑chain KPIs.