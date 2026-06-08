#!/usr/bin/env bash
# Stop all Conda stack processes.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

mkdir -p "${STACK_PID_DIR}"

stop_stack_process "exporter" "${STACK_PID_DIR}/exporter.pid" 8000
stop_stack_process "NSE Portal" "${STACK_PID_DIR}/nse-portal.pid" 3080
stop_stack_process "Grafana" "${STACK_PID_DIR}/grafana.pid" 3000
stop_stack_process "Prometheus" "${STACK_PID_DIR}/prometheus.pid" 9090

echo "Stack stopped."
