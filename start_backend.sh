#!/usr/bin/env bash
# Start the FastAPI backend on port 9050 using the project venv.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV="$SCRIPT_DIR/.venv"
if [[ ! -f "$VENV/bin/python" ]]; then
  echo "ERROR: .venv not found. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements/base.txt"
  exit 1
fi

if [[ ! -f "$SCRIPT_DIR/.env" ]]; then
  echo "ERROR: .env not found. Copy .env.example and fill in your API keys."
  exit 1
fi

echo "Starting Supply Chain Causal GraphRAG backend on http://localhost:9050"
echo "  Docs:          http://localhost:9050/docs"
echo "  Neo4j health:  http://localhost:9050/v1/graph/neo4j-health  (set GRAPH_BACKEND=neo4j)"
echo "  Graph refresh: POST http://localhost:9050/v1/graph/refresh"
echo "  Seed Neo4j:    POST http://localhost:9050/v1/graph/seed-neo4j"
echo ""
echo "  Graph backend: ${GRAPH_BACKEND:-networkx}  (override via GRAPH_BACKEND=neo4j in .env)"
echo ""

export PYTHONPATH="$SCRIPT_DIR"
# Prevent XGBoost and PyTorch from loading conflicting OpenMP runtimes (segfault)
export KMP_DUPLICATE_LIB_OK=TRUE

"$VENV/bin/uvicorn" graphrag_service.main:app \
  --host 0.0.0.0 \
  --port 9050 \
  --reload \
  --reload-dir "$SCRIPT_DIR/graphrag_service" \
  --reload-dir "$SCRIPT_DIR/rca_agent" \
  --reload-dir "$SCRIPT_DIR/recommendation_agent" \
  --reload-dir "$SCRIPT_DIR/graph_loader" \
  --reload-dir "$SCRIPT_DIR/llm_service" \
  --reload-dir "$SCRIPT_DIR/config" \
  --log-level info
