#!/usr/bin/env bash
# Quick health check for all stack endpoints.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

test_url() {
  local name="$1"
  local url="$2"
  local code
  if code="$(curl -sf -o /dev/null -w '%{http_code}' --max-time 5 "${url}" 2>/dev/null)"; then
    echo "[OK]   ${name} -> ${code}"
  else
    echo "[DOWN] ${name} -> unreachable"
  fi
}

echo "LLM Monitoring Stack Status"
echo "Project: ${STACK_ROOT}"
echo ""

if [[ -d "${STACK_PID_DIR}" ]]; then
  for f in "${STACK_PID_DIR}"/*.pid; do
    [[ -f "${f}" ]] || continue
    id="$(cat "${f}" 2>/dev/null || true)"
    state="stopped"
    if [[ -n "${id}" ]] && kill -0 "${id}" 2>/dev/null; then
      state="running"
    fi
    echo "PID  $(basename "${f}" .pid): ${id} (${state})"
  done
fi
echo ""

test_url "NSE Portal" "http://localhost:3080/api/keys"
test_url "Grafana" "http://localhost:3000/api/health"
test_url "Prometheus" "http://localhost:9090/-/healthy"
test_url "Exporter" "http://localhost:8000/health"
test_url "LiteLLM" "http://localhost:4000/health/liveliness"
test_url "Ollama" "http://localhost:11434/api/version"
