#!/usr/bin/env bash
# Initialize PostgreSQL schema + seed (or SQLite fallback via USE_SQLITE=true).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

if [[ -z "${DATABASE_URL:-}" && -z "${USE_SQLITE:-}" ]]; then
  export USE_SQLITE="true"
  echo "DATABASE_URL not set; using SQLite at .data/llm_monitoring.db"
fi

export PYTHONPATH="${STACK_ROOT}"
python="$(get_conda_python)"
"${python}" -c "from monitoring.store import ensure_db; ensure_db(); print('Database ready.')"
