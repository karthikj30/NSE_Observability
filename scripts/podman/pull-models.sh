#!/usr/bin/env bash
# Pull Ollama models into the running ollama container.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman

MODELS=("tinyllama" "phi3:mini")

for model in "${MODELS[@]}"; do
  echo "Pulling ${model}..."
  run_compose exec -T ollama ollama pull "${model}"
done

echo ""
echo "Installed models:"
run_compose exec -T ollama ollama list
