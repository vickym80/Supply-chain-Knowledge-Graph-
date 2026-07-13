# Using Neo4j's Native GraphRAG Package for NL→Cypher Context

**Status: research/planning only — no code has been written.** This document answers the specific question raised alongside `docs/nl2cypher_poc_plan.md`: *can Neo4j's own native GraphRAG functionality provide the schema/example context an LLM needs to generate correct Cypher, instead of hand-rolling that context assembly?* Short answer: yes — the official `neo4j-graphrag` Python package (maintained by Neo4j, distinct from this repo's own hand-built ChromaDB-based retrieval in `entity_resolver.py`) has purpose-built primitives for exactly this. Findings below are grounded in the package's official docs and source (cited at the bottom); nothing here is guessed at.

## 1. What "native GraphRAG" means concretely

`neo4j-graphrag` (PyPI package name, importable as `neo4j_graphrag`) is Neo4j's own GenAI toolkit, separate from generic RAG frameworks. The pieces relevant to NL→Cypher:

| Component | Purpose |
|---|---|
| `neo4j_graphrag.retrievers.Text2CypherRetriever` | Converts NL question → Cypher (via LLM) → executes it → returns rows. **This is the direct answer to "generate the relevant Cypher query."** |
| `neo4j_graphrag.schema.get_schema(driver)` | Auto-introspects a live Neo4j database's node labels, properties, and relationship patterns into the schema string the LLM prompt needs — no manual schema-writing required (though see §5 on why manual curation is still recommended here). |
| `neo4j_graphrag.retrievers.VectorRetriever` / `VectorCypherRetriever` / `HybridRetriever` | Vector-similarity search backed by a **native Neo4j vector index** (not an external vector DB) — usable to retrieve the most relevant few-shot NL→Cypher examples per incoming question, rather than injecting a fixed static list every time. |
| `neo4j_graphrag.GraphRAG` | Top-level orchestrator: wraps a retriever + an LLM to turn retrieved rows into a final natural-language answer, in one call. |
| `neo4j_graphrag.llm.OpenAILLM` / `AnthropicLLM` / `VertexAILLM` | Thin wrapper classes implementing a common `LLMInterface`, calling the same underlying SDKs this repo already depends on (`openai`, `anthropic` — both already in `requirements/base.txt`). |

## 2. `Text2CypherRetriever` — the core piece

Real constructor signature (from source):

```python
Text2CypherRetriever(
    driver: neo4j.Driver,
    llm: LLMInterface,
    neo4j_schema: Optional[str] = None,
    examples: Optional[list[str]] = None,
    result_formatter: Optional[Callable[[neo4j.Record], RetrieverResultItem]] = None,
    custom_prompt: Optional[str] = None,
    neo4j_database: Optional[str] = None,
)
```

**Schema context:** if `neo4j_schema` is omitted (and no `custom_prompt` given), the retriever automatically calls `get_schema(driver)` internally and raises a `SchemaFetchError` if that introspection fails. So "additional context for the LLM" is not something this POC needs to build from scratch — it's a documented, built-in behavior. The auto-fetched schema looks like:

```
Node properties:
Person {name: STRING, born: INTEGER}
Movie {tagline: STRING, title: STRING, released: INTEGER}
Relationship properties:
ACTED_IN {roles: LIST}
The relationships:
(:Person)-[:ACTED_IN]->(:Movie)
(:Person)-[:DIRECTED]->(:Movie)
```

Applied to this repo's ontology, an auto-fetched (or hand-curated — see §5) schema would look like:

```
Node properties:
KPI {id: STRING, name: STRING, directionality: STRING, outcome_column: STRING}
CausalDriver {id: STRING, name: STRING, description: STRING}
IntermediateFactor {id: STRING, name: STRING}
Intervention {id: STRING, name: STRING, approval_required: BOOLEAN, action_owner: STRING}
SKU {id: STRING}
DistributionCenter {id: STRING}
Supplier {id: STRING}
Relationship properties:
CAUSES {confidence: FLOAT, ate_estimate: FLOAT, lag_days_min: INTEGER, lag_days_max: INTEGER, is_validated: BOOLEAN}
The relationships:
(:CausalDriver)-[:CAUSES]->(:IntermediateFactor)
(:CausalDriver)-[:CAUSES]->(:KPI)
(:IntermediateFactor)-[:CAUSES]->(:KPI)
(:CausalDriver)-[:CONTRIBUTES_TO]->(:KPI)
(:InstanceRecord)-[:EVIDENCES]->(:CausalDriver)
(:Intervention)-[:MITIGATES]->(:CausalDriver)
```

**Few-shot examples:** passed as `examples: list[str]`, each formatted like `"USER INPUT: '<question>' QUERY: <cypher>"`, joined with newlines and injected into the prompt template. For this ontology, the examples that matter most are the ones covering its distinctive pattern — variable-length causal-chain traversal — since that's not something a generic few-shot set (e.g. movie-graph examples in the library's own docs) would demonstrate:

```python
examples = [
    "USER INPUT: 'Which drivers can eventually cause stockout_rate to increase?' "
    "QUERY: MATCH (d:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->(k:KPI {id:'stockout_rate'}) "
    "RETURN DISTINCT d.id, d.name",

    "USER INPUT: 'List suppliers whose average lead time exceeds 30 days.' "
    "QUERY: MATCH (s:Supplier)-[:FROM_SUPPLIER]-(po:PurchaseOrder) "
    "WITH s, avg(po.lead_time_days_actual) AS avg_lead "
    "WHERE avg_lead > 30 RETURN s.id, avg_lead",

    "USER INPUT: 'Which interventions do not require approval?' "
    "QUERY: MATCH (i:Intervention {approval_required: false}) RETURN i.id, i.name, i.action_owner",
]

retriever = Text2CypherRetriever(
    driver=driver,
    llm=OpenAILLM(model_name="gpt-4o-mini"),
    neo4j_schema=curated_ontology_schema,   # see §5 — hand-curated, not auto-fetched
    examples=examples,
)
result = retriever.search(query_text="Why might a supplier delay eventually spike stockouts?")
```

## 3. Built-in safety: read-only enforcement

This directly derisks one of the biggest concerns with an LLM writing arbitrary Cypher: the retriever inspects the generated query's `query_type` and **refuses to execute anything that isn't read-only**, raising `Text2CypherRetrievalError` with a message like `"Refusing to execute non-read-only Cypher (query_type=...)"`. This is real, documented library behavior, not something this POC needs to implement. It should still be treated as one layer of defense, not the only one — see `docs/nl2cypher_poc_plan.md` §5/§6 for the recommended second layer (a dedicated read-only Neo4j database role), since this check runs in application code, not enforced by the database connection itself.

## 4. Native vector-index few-shot retrieval (Phase 3 upgrade path)

Rather than always injecting the same static `examples` list (fine for a Phase-1 POC, but it doesn't improve as more real questions get answered), the package's `VectorRetriever`/`VectorCypherRetriever` can retrieve the *k most similar* past NL→Cypher examples to the current question, from a **native Neo4j vector index** — i.e., the example pairs live as nodes in the same Neo4j database being queried, with an embedding property, rather than in an external store.

This is notable in this specific repo because entity resolution (`graphrag_service/entity_resolver.py`) already runs its own separate embedding search against a **ChromaDB** store for KPI/SKU/DC name matching. Standardizing example retrieval on Neo4j's native vector index (rather than adding a *second* external vector store just for this new use case) would mean:
- One fewer moving part to deploy/operate for this POC.
- Example pairs co-located with the graph they describe, addressable by the same Cypher tooling as everything else.

This is **not** a suggestion to migrate the existing entity-resolution embedding store — that's working, in-production infrastructure and out of scope here. It's an observation that *this new* use case doesn't need to introduce Chroma (or any external vector DB) dependency at all if it uses Neo4j's own vector index from the start.

## 5. Why hand-curate the schema instead of always using `get_schema()` raw

The auto-fetch is real and works, but applied to this Neo4j instance today it would introspect **all 655 live nodes' labels**, including the bulk mock instance data (`Customer`, `PurchaseOrder`, `InventorySnapshot`, `DemandForecastSnapshot`, `Shipment`, `KPIObservation` — 100 each) alongside the 42-node core ontology (`KPI`, `CausalDriver`, `IntermediateFactor`, `Intervention`, `SKU`, `DistributionCenter`, `Supplier`, `GoldTable`). Most analyst questions will be about the ontology layer (causal structure, interventions) or simple aggregates over instance data — but a giant undifferentiated schema string in every prompt is wasted tokens and, more importantly, more surface area for the LLM to pick the wrong label/relationship. Recommendation: maintain a **hand-curated schema string** (or two — "ontology-only" and "full") rather than defaulting to the raw auto-fetch, at least for Phase 1. `get_schema()` remains useful as a starting point to generate that curated string once, and to detect drift later (diff the auto-fetched schema against the curated one after ontology changes).

## 6. Combining with `GraphRAG` for a synthesized answer (optional)

```python
from neo4j_graphrag.llm import OpenAILLM
from neo4j_graphrag.retrievers import Text2CypherRetriever
from neo4j_graphrag.generation import GraphRAG

llm = OpenAILLM(model_name="gpt-4o-mini")
retriever = Text2CypherRetriever(driver=driver, llm=llm, neo4j_schema=curated_schema, examples=examples)
rag = GraphRAG(retriever=retriever, llm=llm)

response = rag.search(query_text="Which suppliers have the longest average lead times?")
print(response.answer)          # plain-English answer
print(response.retriever_result) # the generated Cypher + raw rows, for the "show your work" UI panel
```

This mirrors the existing RCA flow's two-call shape (`POST /v1/rca/query` then `POST /v1/rca/explain/stream`) — a structured result plus an optional natural-language gloss on top — so if this POC graduates to a real feature, it can reuse the same "structured data + streamed prose, shown side by side" UI pattern already established by `ExplanationStream`/`EvidencePanel` on the RCA page, rather than inventing a new UI paradigm.

## 7. Dependency footprint

Adding `neo4j-graphrag` to `requirements/base.txt`:
- Depends on `neo4j` — already pinned `>=5.18.0` here, compatible.
- Ships LLM wrapper classes for `openai`/`anthropic`/Vertex AI — the first two are already project dependencies; no new model vendor lock-in.
- Does **not** require Chroma, Redis, or any of this repo's other existing retrieval infrastructure — it can be evaluated in complete isolation from the RCA pipeline, which is consistent with keeping this a genuinely separate use case (per `docs/nl2cypher_poc_plan.md` §1).

## References

- [User Guide: RAG — neo4j-graphrag-python documentation](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_rag.html)
- [neo4j_graphrag.retrievers.text2cypher source](https://neo4j.com/docs/neo4j-graphrag-python/current/_modules/neo4j_graphrag/retrievers/text2cypher.html)
- [Effortless RAG with Text2CypherRetriever — Neo4j blog](https://neo4j.com/blog/developer/effortless-rag-text2cypherretriever/)
- [neo4j/neo4j-graphrag-python on GitHub](https://github.com/neo4j/neo4j-graphrag-python)
- [API Documentation — neo4j-graphrag-python](https://neo4j.com/docs/neo4j-graphrag-python/current/api.html)
- [Neo4j GraphRAG Python Package — Developer Guides](https://neo4j.com/developer/genai-ecosystem/graphrag-python/)
- [neo4j-graphrag on PyPI](https://pypi.org/project/neo4j-graphrag/)
