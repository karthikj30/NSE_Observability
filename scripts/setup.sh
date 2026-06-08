#!/usr/bin/env bash
# One-time setup: conda env, Grafana/Loki binaries, dashboard JSON.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

cd "${STACK_ROOT}"
initialize_conda || true

echo "Creating conda environment '${STACK_ENV_NAME}'..."
if ! invoke_conda env create -f environment.yml 2>/dev/null; then
  echo "Updating existing environment..."
  invoke_conda env update -f environment.yml --prune
fi

echo "Installing Grafana binaries..."
bash "${SCRIPT_DIR}/install-tools.sh"

echo "Applying NSE Grafana branding..."
bash "${SCRIPT_DIR}/apply-grafana-branding.sh"

echo "Generating Grafana dashboards..."
invoke_python_script scripts/build-dashboards.py
invoke_python_script scripts/build-api-dashboard.py

echo "Initializing usage database..."
bash "${SCRIPT_DIR}/init-db.sh"

echo ""
echo "Setup complete."
echo ""
echo "Pull Ollama models:"
echo "  ollama pull tinyllama"
echo "  ollama pull phi3:mini"
echo ""
echo "Start the stack:"
echo "  ./scripts/start-stack.sh"
