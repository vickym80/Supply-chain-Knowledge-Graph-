# POC Plan: Natural Language → Cypher Query Assistant

**Status: planning only — no code has been written for this use case.** This document scopes a standalone proof-of-concept, separate from the existing RCA pipeline, that lets an analyst ask an ad hoc question in plain English and get back a runnable (read-only) Cypher query plus its results, without going through the RCA agent's fixed causal-path retrieval/scoring/estimation pipeline.

## 1. Why this is a *separate* use case, not an RCA extension

The existing RCA flow (`docs/rca_walkthrough_sku1002_stockout.md`) is intentionally narrow: it resolves a question to a `(kpi, sku, dc, time_window)` tuple, then walks `CausalDriver → ... → KPI` paths through a fixed scorer/DoWhy/ranker pipeline. That's the right shape for "why did X happen," but it can't answer general graph questions that don't fit that mold, e.g.:

- "List all suppliers with an average lead time over 30 days."
- "Which SKUs have more than 3 stockout evidence records in the last month?"
- "Show me every intervention that doesn't require approval and targets forecast error."
- "What's the shortest causal path between component_shortage and any KPI?"

These are legitimate analyst questions, but forcing them through `entity_resolver.py` + `hybrid_retriever.py` would mean either bending those components to do something they weren't designed for, or hand-writing a new Cypher endpoint per question — neither scales. A general NL→Cypher assistant is a different tool for a different job: broad, ad hoc, read-only graph exploration, sitting *alongside* the RCA agent, not inside it.

**Non-goals for this POC:**
- Not a replacement for the causal path retrieval/scoring/DoWhy pipeline — that logic stays as-is.
- Not a write/mutation capability — every generated query must be provably read-only.
- Not a new source of "ranked root causes" — this is a query tool, not an inference tool.

## 2. Proposed architecture

A new, isolated module — suggested name `nl2cypher_service/` — sitting next to `graphrag_service/`, `rca_agent/`, etc., with its own FastAPI router mounted at `/v1/nl2cypher/*` (or a fully separate service if it should be deployable independently; TBD in Phase 1 based on how much the team wants it decoupled from the RCA backend's release cycle).

**Reused from the existing codebase:**
- Neo4j connection settings (`.env`'s `NEO4J_URI`/`NEO4J_USER`/`NEO4J_PASSWORD`/`NEO4J_DATABASE`) — same instance, same driver version (`neo4j>=5.18.0`, already satisfies this feature's requirements).
- LLM provider credentials (`OPENAI_API_KEY`/`ANTHROPIC_API_KEY`) — already in `.env` for the RCA explanation stage.
- Auth (`require_analyst` dependency) — this should sit behind the same gate as everything else in `graphrag_service/main.py`.

**New dependency:** the official `neo4j-graphrag` PyPI package (see `docs/neo4j_native_graphrag_text2cypher.md` for the full technical breakdown of what it provides). It depends on `neo4j` (already `>=5.18.0` here) and ships its own thin LLM wrapper classes (`OpenAILLM`, `AnthropicLLM`) that call the same underlying `openai`/`anthropic` SDKs already in `requirements/base.txt` — no new model vendor, just a different call-site interface than this repo's own `llm_service/llm_factory.py` abstraction. That means an adapter isn't strictly required (the library's wrappers can be used directly), but if the team wants every LLM call in the project to go through one abstraction, a thin `LLMInterface`-conforming shim around `llm_service`'s existing client would be a small, isolated piece of work in Phase 2.

## 3. Pipeline shape

```
NL question
   │
   ▼
[1] Schema context assembly  ──────────  curated ontology schema string (not the raw
   │                                      auto-introspected 600+-node instance schema —
   │                                      see §5 risk notes)
   ▼
[2] Few-shot example selection  ───────  Phase 1: static curated list
   │                                      Phase 3: Neo4j-native vector-indexed retrieval
   │                                      of the k most relevant past examples
   ▼
[3] Cypher generation  ─────────────────  neo4j_graphrag.retrievers.Text2CypherRetriever
   │                                      (LLM call with schema + examples in the prompt)
   ▼
[4] Safety gate  ───────────────────────  library-native: refuses any generated query
   │                                      whose query_type != "r" (read-only)
   │                                      + app-level defense in depth (see §6)
   ▼
[5] Execution  ──────────────────────────  runs against Neo4j, returns raw rows
   │
   ▼
[6] (optional) Answer synthesis  ───────  neo4j_graphrag.GraphRAG wraps [3]+[5] and asks
   │                                      the LLM to turn raw rows into a plain-English
   │                                      answer, mirroring the RCA flow's ExplanationStream
   ▼
UI: generated Cypher (editable) + result table + optional NL answer
```

Steps 1–4 map directly onto real, documented `neo4j-graphrag` primitives — this isn't a from-scratch NL2SQL/NL2Cypher implementation, it's wiring together an existing, maintained library. Step 6 is optional polish, not required for the POC to be useful (a correct Cypher query + a result table is already valuable on its own).

## 4. Human-in-the-loop by design

Per the library's own documentation: *"The LLM-generated query is not guaranteed to be syntactically correct."* This POC should never auto-execute a generated query against production data without the analyst seeing it first. The UI step should show the generated Cypher in an editable code box before running it — same trust model as the RCA flow's `EvidencePanel` showing raw metric deltas next to the LLM's prose (§7 of the RCA walkthrough doc): the generated artifact is surfaced, not hidden, so a wrong or misleading query is visible before it does anything.

## 5. Key risks

| Risk | Why it matters here specifically | Mitigation |
|---|---|---|
| Schema-string bloat | Auto-fetching the full live Neo4j schema (`get_schema(driver)`) would include the ~600-node mock instance data's labels/properties (`Customer`, `PurchaseOrder`, `InventorySnapshot`, etc.), not just the 42-node core ontology — a much bigger, noisier prompt than needed for most questions | Hand-curate a trimmed schema string (or two: one "ontology-only" and one "full," selectable) rather than always using the raw auto-fetch |
| Variable-length path syntax | This ontology's most distinctive pattern is `[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]` (see `cypher_templates.py`'s `build_causal_path_query`) — a pattern most generic Text2Cypher few-shot sets won't cover well out of the box | Seed the few-shot example set with 2-3 examples specifically covering variable-length relationship paths on this schema, not generic movie-graph examples |
| Read-only enforcement is app-level Python, not DB-level | `Text2CypherRetriever` checks `query_type != "r"` in library code before executing — a real safeguard, but it's still the application trusting its own check, not the database refusing writes | Defense in depth: create a dedicated read-only Neo4j user/role for this feature's driver connection, so even a library bug or bypass can't mutate data |
| Statistical/semantic correctness of generated Cypher | An LLM can generate a query that *runs* successfully but answers a subtly different question than asked (e.g. counting nodes vs. counting relationships) | Build a small regression test set (§7) of question → expected-result pairs against the known mock data, and treat "% of test set producing the correct answer" as the real success metric, not just "% that execute without error" |

## 6. Phasing

- **Phase 0 (this document):** planning only.
- **Phase 1 — MVP spike:** a single new endpoint (or even a standalone script/notebook first, to iterate faster on prompt/example quality before committing to an API shape) wiring `Text2CypherRetriever` to the live Neo4j instance with a static, hand-written example list and a curated ontology-only schema string. Validate manually against a test question set (§7). No UI yet.
- **Phase 2 — Hardening:** dedicated read-only Neo4j role, query row-limit/timeout enforcement, structured logging of every generated Cypher query (for audit — mirrors the existing `structlog` usage elsewhere in the backend), and wrapping with `GraphRAG` for optional NL answer synthesis.
- **Phase 3 — Native vector-index few-shot retrieval:** promote the static example list into a Neo4j-native vector index of past NL→Cypher example pairs, retrieved per-question via `VectorCypherRetriever` instead of always injecting the same fixed list — see `docs/neo4j_native_graphrag_text2cypher.md` §4 for the mechanics. This is where curated examples can grow over time from real analyst usage without prompt bloat.
- **Phase 4 — UI:** a new page (e.g. `/explore` or `/ask`) with a chat-style input, an editable Cypher preview pane, a result table, and (if Phase 2's synthesis is enabled) a plain-English answer — gated behind the same `require_analyst` auth as the rest of the app.

## 7. Success criteria for the POC (Phase 1 exit bar)

Build a test set of ~15-20 representative questions spanning: simple lookups ("list all suppliers"), filtered aggregations ("SKUs with stockout evidence count > 3"), and multi-hop causal traversals ("paths from component_shortage to any KPI"). For each:
- Does the generated Cypher execute without error?
- Does it return the same rows a hand-written reference query would, run against the current mock data?

A reasonable bar to move to Phase 2 is **most simple/filtered questions correct, with the multi-hop causal-traversal category understood to be the hardest** (per §5's variable-length-path risk) — that category's pass rate is exactly the signal for whether more few-shot examples or a custom prompt template are needed before wider rollout.

## 8. Open questions for the team before Phase 1 starts

- Should this be a new router inside the existing `graphrag_service` FastAPI app, or a genuinely separate deployable service? (Leaning toward "new router in the same app" for the POC, since it reuses the same Neo4j connection and auth — but flagging this as a decision point, not resolved by this doc.)
- Which LLM provider should Phase 1 target first — reuse whichever this environment already has configured (`.env`'s `LLM_PROVIDER`), or intentionally test both since `neo4j-graphrag` ships wrappers for each?
- Should generated queries ever be allowed to execute automatically (no human review), for a trusted internal automation use case, or should human-in-the-loop review (§4) be a permanent, non-optional gate? This affects how much effort to put into automated correctness testing (§7) vs. UI review affordances (§4).

See `docs/neo4j_native_graphrag_text2cypher.md` for the technical deep dive on the `neo4j-graphrag` library capabilities this plan builds on.
