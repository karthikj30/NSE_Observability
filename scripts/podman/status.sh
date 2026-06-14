#!/usr/bin/env bash
# Health check for Podman stack services.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman

check_url() {
  local name="$1"
  local url="$2"
  if curl -sf "${url}" >/dev/null 2>&1; then
    echo "[OK]   ${name}  ${url}"
  else
    echo "[FAIL] ${name}  ${url}"
  fi
}

echo "Container status:"
run_compose ps

NSE_PORTAL_HOST_PORT="$(podman_env_value NSE_PORTAL_HOST_PORT 3080)"
GRAFANA_HOST_PORT="$(podman_env_value GRAFANA_HOST_PORT 3000)"
PROMETHEUS_HOST_PORT="$(podman_env_value PROMETHEUS_HOST_PORT 9090)"
EXPORTER_HOST_PORT="$(podman_env_value EXPORTER_HOST_PORT 8000)"
OLLAMA_HOST_PORT="$(podman_env_value OLLAMA_HOST_PORT 11434)"
LITELLM_HOST_PORT="$(podman_env_value LITELLM_HOST_PORT 4000)"

echo ""
echo "HTTP health:"
check_url "NSE Portal" "http://localhost:${NSE_PORTAL_HOST_PORT}/api/keys"
check_url "Grafana" "http://localhost:${GRAFANA_HOST_PORT}/api/health"
check_url "Prometheus" "http://localhost:${PROMETHEUS_HOST_PORT}/-/healthy"
check_url "Exporter" "http://localhost:${EXPORTER_HOST_PORT}/metrics"
check_url "Ollama" "http://localhost:${OLLAMA_HOST_PORT}/api/tags"
check_url "LiteLLM" "http://localhost:${LITELLM_HOST_PORT}/health/liveliness"
