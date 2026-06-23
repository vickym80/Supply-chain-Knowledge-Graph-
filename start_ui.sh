#!/usr/bin/env bash
# Start the Next.js frontend on port 9002.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UI_DIR="$SCRIPT_DIR/ui"

if [[ ! -d "$UI_DIR/node_modules" ]]; then
  echo "node_modules not found. Installing..."
  cd "$UI_DIR" && npm install
fi

echo "Starting Supply Chain Causal GraphRAG UI on http://localhost:9002"
echo ""

cd "$UI_DIR"
npm run dev
