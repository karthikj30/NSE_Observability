#!/usr/bin/env bash
# Send real Ollama requests for all 4 projects (API keys A–D).
set -euo pipefail
BASE="${BASE:-http://localhost:8000}"

if ! curl -sf "${BASE}/health" >/dev/null 2>&1; then
  echo "Exporter not running. Start stack: ./scripts/start-stack.sh"
  exit 1
fi

generate_one() {
  local api_key="$1"
  local model="$2"
  local project="$3"
  local prompt="$4"
  echo ""
  echo "[${project}] model=${model} key=${api_key}"
  if curl -sf -X POST "${BASE}/generate" \
    -H "X-API-Key: ${api_key}" \
    -H "Content-Type: application/json" \
    -d "{\"model\":\"${model}\",\"prompt\":\"${prompt}\"}" \
    --max-time 300; then
    echo ""
  else
    echo "  SKIP: request failed"
  fi
}

generate_one "sk-tiny-A-1" "tinyllama" "Project A" "Summarize LLM health checks in one sentence."
generate_one "sk-tiny-B-2" "tinyllama" "Project B" "What is token usage tracking?"
generate_one "sk-phi3-C-1" "phi3:mini" "Project C" "Explain GPU monitoring for inference servers briefly."
generate_one "sk-phi3-D-2" "phi3:mini" "Project D" "List two Prometheus metrics for LLM latency."

echo ""
echo "Refresh NSE dashboard: http://localhost:3080"
