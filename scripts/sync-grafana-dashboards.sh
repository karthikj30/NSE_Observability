#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

sync_grafana_dashboards
invoke_python_script scripts/build-dashboards.py
invoke_python_script scripts/build-api-dashboard.py
echo "Dashboards synced and regenerated."
