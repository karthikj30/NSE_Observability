#!/usr/bin/env bash
# Shared helpers for Podman Compose scripts.
set -euo pipefail

_PODMAN_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PODMAN_ROOT="$(cd "${_PODMAN_LIB_DIR}/../.." && pwd)"
export LLM_MONITORING_COMPOSE_FILE="${PODMAN_ROOT}/compose.yaml"

require_podman() {
  if ! command -v podman >/dev/null 2>&1; then
    cat <<'EOF' >&2
Podman was not found on PATH.

Install Podman:
  Linux:   https://podman.io/docs/installation
  Windows: https://podman-desktop.io/
  macOS:   brew install podman

Then run this script again.
EOF
    exit 1
  fi
}

compose_cmd() {
  if podman compose version >/dev/null 2>&1; then
    echo "podman compose"
    return
  fi
  if command -v podman-compose >/dev/null 2>&1; then
    echo "podman-compose"
    return
  fi
  cat <<'EOF' >&2
Neither `podman compose` nor `podman-compose` is available.

Install Podman 4.1+ (built-in compose) or:
  pip install podman-compose
EOF
  exit 1
}

run_compose() {
  local cmd
  cmd="$(compose_cmd)"
  if [[ -f "${PODMAN_ROOT}/.env" ]]; then
    # shellcheck disable=SC2086
    ${cmd} --env-file "${PODMAN_ROOT}/.env" -f "${LLM_MONITORING_COMPOSE_FILE}" "$@"
  else
    # shellcheck disable=SC2086
    ${cmd} -f "${LLM_MONITORING_COMPOSE_FILE}" "$@"
  fi
}

podman_env_value() {
  local key="$1"
  local default_value="$2"
  local env_file="${PODMAN_ROOT}/.env"
  if [[ -f "${env_file}" ]]; then
    local value
    value="$(awk -F= -v key="${key}" '$1 == key {print substr($0, index($0, "=") + 1); exit}' "${env_file}")"
    if [[ -n "${value}" ]]; then
      printf '%s\n' "${value}"
      return
    fi
  fi
  printf '%s\n' "${default_value}"
}
