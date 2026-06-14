#!/usr/bin/env bash
# Stop and remove Podman stack containers (keeps volumes).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman

echo "Stopping LLM monitoring stack..."
run_compose down

echo "Done. Data volumes preserved (postgres, ollama models, prometheus, grafana)."
