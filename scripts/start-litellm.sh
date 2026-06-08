#!/usr/bin/env bash
# Start LiteLLM proxy on :4000 (virtual API keys -> Ollama, DB usage callback).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

export USE_SQLITE="${USE_SQLITE:-true}"
export LITELLM_MASTER_KEY="${LITELLM_MASTER_KEY:-sk-master}"
export PYTHONPATH="${STACK_ROOT}:${PYTHONPATH:-}"
export LITELLM_CALLBACKS="db_usage_callback"

bash "${SCRIPT_DIR}/init-db.sh"

cd "${STACK_ROOT}"
prefix="$(get_conda_prefix)"
litellm="${prefix}/bin/litellm"
if [[ ! -x "${litellm}" ]]; then
  litellm="litellm"
fi

echo "Starting LiteLLM on :4000..."
exec "${litellm}" --config "${STACK_ROOT}/litellm/config.yaml" --port 4000
