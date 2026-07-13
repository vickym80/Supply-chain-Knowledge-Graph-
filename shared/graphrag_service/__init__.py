"""GraphRAG service package.

This package implements a simple FastAPI service that resolves user queries and
retrieves relevant causal paths from an in‑memory graph.  It demonstrates
how to parse questions, perform graph traversal, score candidate paths and
assemble a structured context object suitable for downstream RCA.
"""