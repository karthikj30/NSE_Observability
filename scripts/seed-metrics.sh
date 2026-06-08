#!/usr/bin/env bash
# Quick seed so Prometheus/Grafana panels have LLM request metrics after a stack restart.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE="${BASE:-http://localhost:8000}"

if ! curl -sf "${BASE}/health" >/dev/null 2>&1; then
  echo "Exporter not reachable at ${BASE}. Start the stack first: ./scripts/start-stack.sh"
  exit 1
fi

echo "Seeding LLM metrics (calls Ollama; may take 30-90 seconds)..."
bash "${SCRIPT_DIR}/generate-traffic.sh"

if curl -sf "http://localhost:9090/api/v1/query?query=sum(llm_requests_total)" | grep -q '"result":\['; then
  echo "[OK] Prometheus has llm_requests_total series."
else
  echo "[WARN] Prometheus still shows no llm_requests_total. Check exporter logs."
fi
