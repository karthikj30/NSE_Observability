#!/usr/bin/env bash
# Start the full Podman observability stack.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman
mkdir -p logs

if [[ ! -f .env && -f .env.example ]]; then
  cp .env.example .env
fi

echo "Starting LLM monitoring stack..."
run_compose up -d

NSE_PORTAL_HOST_PORT="$(podman_env_value NSE_PORTAL_HOST_PORT 3080)"
GRAFANA_HOST_PORT="$(podman_env_value GRAFANA_HOST_PORT 3000)"
PROMETHEUS_HOST_PORT="$(podman_env_value PROMETHEUS_HOST_PORT 9090)"
EXPORTER_HOST_PORT="$(podman_env_value EXPORTER_HOST_PORT 8000)"
OLLAMA_HOST_PORT="$(podman_env_value OLLAMA_HOST_PORT 11434)"
LITELLM_HOST_PORT="$(podman_env_value LITELLM_HOST_PORT 4000)"

echo ""
echo "Stack starting. Endpoints:"
echo "  NSE Portal:  http://localhost:${NSE_PORTAL_HOST_PORT}"
echo "  Grafana:     http://localhost:${GRAFANA_HOST_PORT}  (admin / admin)"
echo "  Prometheus:  http://localhost:${PROMETHEUS_HOST_PORT}"
echo "  Exporter:    http://localhost:${EXPORTER_HOST_PORT}"
echo "  Ollama:      http://localhost:${OLLAMA_HOST_PORT}"
echo "  LiteLLM:     http://localhost:${LITELLM_HOST_PORT}"
echo ""
echo "Pull Ollama models (first run): ./scripts/podman/pull-models.sh"
echo "Check health:                  ./scripts/podman/status.sh"
echo "Stop stack:                    ./scripts/podman/down.sh"
