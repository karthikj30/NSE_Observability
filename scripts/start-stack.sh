#!/usr/bin/env bash
# Start full observability stack: Prometheus, Grafana, Ollama exporter (Conda, no Docker).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

stack_tools_ok() {
  get_prometheus_binary >/dev/null 2>&1 &&
    get_grafana_server >/dev/null 2>&1
}

if ! stack_tools_ok; then
  echo "Binaries missing or incomplete."
  echo "Run ./scripts/install-tools.sh once (requires internet) and then retry."
  exit 1
fi

mkdir -p "${STACK_PID_DIR}" "${STACK_DATA_DIR}/prometheus" "${STACK_DATA_DIR}/grafana"

sync_grafana_dashboards
apply_grafana_branding

prom_bin="$(get_prometheus_binary)"
gf_line="$(get_grafana_server)"

prom_pid="${STACK_PID_DIR}/prometheus.pid"
export_pid="${STACK_PID_DIR}/exporter.pid"

prom_config="${STACK_ROOT}/prometheus/prometheus.yml"
prom_data="${STACK_DATA_DIR}/prometheus"
logs_dir="${STACK_ROOT}/logs"
stack_logs_dir="${logs_dir}/stack"
mkdir -p "${logs_dir}" "${stack_logs_dir}"

echo "Starting Prometheus on :9090..."
stop_stack_process "Prometheus" "${prom_pid}" 9090
start_detached_process "${prom_pid}" "${stack_logs_dir}/prometheus.log" "${STACK_ROOT}/prometheus" \
  "${prom_bin}" \
  --config.file="${prom_config}" \
  --storage.tsdb.path="${prom_data}" \
  --web.listen-address=:9090

start_grafana_server

conda_python="$(get_conda_python)"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
export LOG_DIR="${logs_dir}"
# Prompts/logs are stored in PostgreSQL/SQLite via NSE portal.
export USE_LOKI="${USE_LOKI:-false}"
export LOKI_URL=""
export LOG_PROMPT_TEXT="${LOG_PROMPT_TEXT:-true}"
export NSE_PORTAL_URL="${NSE_PORTAL_URL:-http://127.0.0.1:3080}"
export USE_SQLITE="${USE_SQLITE:-true}"
export PYTHONPATH="${STACK_ROOT}"
export SIMULATE_GPU="${SIMULATE_GPU:-false}"

echo "Starting Ollama exporter on :8000..."
stop_stack_process "exporter" "${export_pid}" 8000
start_detached_process "${export_pid}" "${stack_logs_dir}/exporter.log" "${STACK_ROOT}" \
  "${conda_python}" "${STACK_ROOT}/ollama-exporter/exporter.py"

start_nse_portal

sleep 2
if ! test_prometheus_metrics; then
  echo ""
  echo "No LLM metrics in Prometheus yet (normal after restart)."
  echo "Populate dashboards: ./scripts/seed-metrics.sh"
fi

echo ""
echo "Stack running (Conda, no Docker):"
echo "  NSE Portal:  http://localhost:3080  (recommended UI)"
echo "  Grafana:     http://127.0.0.1:3000/login  (admin / admin)"
echo "  Prometheus:  http://localhost:9090"
echo "  Exporter:    http://localhost:8000"
echo "  Ollama:      http://localhost:11434"
echo ""
echo "Generate traffic: ./scripts/generate-traffic.sh"
echo "Stop stack:       ./scripts/stop-stack.sh"
echo "Logs:             logs/stack/*.log"
