#!/usr/bin/env bash
# Send test prompts to each monitored model so Grafana dashboards populate.
set -euo pipefail
BASE="${BASE:-http://localhost:8000}"

post_generate() {
  local model="$1"
  local prompt="$2"
  echo "Generating traffic for ${model}..."
  curl -sf -X POST "${BASE}/generate" \
    -H "Content-Type: application/json" \
    -d "{\"model\":\"${model}\",\"prompt\":\"${prompt}\"}"
  echo ""
}

post_generate "tinyllama" "List three signs that an LLM inference server is healthy."
post_generate "phi3:mini" "Explain observability for LLM APIs in two short sentences."

echo ""
echo "Done. Open Grafana dashboards:"
echo "  LLM - TinyLlama"
echo "  LLM - Phi-3 Mini"
echo "  LLM - All Models"
