# Shared paths and helpers for the Conda observability stack (Linux / macOS).
set -euo pipefail

_STACK_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export STACK_ROOT="$(cd "${_STACK_LIB_DIR}/../.." && pwd)"
export STACK_PID_DIR="${STACK_ROOT}/.run"
export STACK_DATA_DIR="${STACK_ROOT}/.data"
export STACK_TOOLS_DIR="${STACK_ROOT}/.tools"
export STACK_ENV_NAME="llm-monitoring-poc"

export STACK_PROMETHEUS_VERSION="3.12.0"
export STACK_GRAFANA_VERSION="11.4.0"
export STACK_LOKI_VERSION="3.3.2"

_stack_os() {
  uname -s | tr '[:upper:]' '[:lower:]'
}

_stack_arch() {
  local arch
  arch="$(uname -m)"
  case "${arch}" in
    x86_64|amd64) echo "amd64" ;;
    aarch64|arm64) echo "arm64" ;;
    *) echo "${arch}" ;;
  esac
}

_stack_platform_tag() {
  local os arch
  os="$(_stack_os)"
  arch="$(_stack_arch)"
  case "${os}" in
    linux) echo "linux-${arch}" ;;
    darwin) echo "darwin-${arch}" ;;
    *) echo "${os}-${arch}" ;;
  esac
}

initialize_conda() {
  if command -v conda >/dev/null 2>&1; then
    return 0
  fi
  local candidates=(
    "${HOME}/miniconda3/bin/conda"
    "${HOME}/anaconda3/bin/conda"
    "${HOME}/miniforge3/bin/conda"
    "/opt/conda/bin/conda"
  )
  local c
  for c in "${candidates[@]}"; do
    if [[ -x "${c}" ]]; then
      export PATH="$(dirname "${c}"):${PATH}"
      return 0
    fi
  done
  return 1
}

invoke_conda() {
  if ! initialize_conda; then
    cat <<'EOF' >&2
Conda was not found on PATH.

Install Miniconda: https://docs.conda.io/en/latest/miniconda.html
Then open a new shell and run:
  conda init bash
Restart the terminal, then run:
  ./scripts/setup.sh
EOF
    exit 1
  fi
  conda "$@"
}

get_conda_prefix() {
  if ! initialize_conda; then
    cat <<'EOF' >&2
Conda was not found on PATH.

Install Miniconda: https://docs.conda.io/en/latest/miniconda.html
Then open a new shell and run:
  conda init bash
Restart the terminal, then run:
  ./scripts/setup.sh
EOF
    exit 1
  fi
  local prefix
  prefix="$(conda run -n "${STACK_ENV_NAME}" python -c "import sys; print(sys.prefix)" 2>/dev/null || true)"
  if [[ -z "${prefix}" ]]; then
    echo "Conda env '${STACK_ENV_NAME}' not found. Run ./scripts/setup.sh first." >&2
    exit 1
  fi
  echo "${prefix}"
}

get_conda_python() {
  echo "$(get_conda_prefix)/bin/python"
}

get_prometheus_binary() {
  local tag dir binary
  tag="$(_stack_platform_tag)"
  dir="${STACK_TOOLS_DIR}/prometheus-${STACK_PROMETHEUS_VERSION}.${tag}"
  binary="${dir}/prometheus"
  if [[ -x "${binary}" ]]; then
    echo "${binary}"
    return
  fi
  local match
  match="$(find "${STACK_TOOLS_DIR}" -maxdepth 2 -name prometheus -type f -perm -111 2>/dev/null | head -n 1 || true)"
  if [[ -n "${match}" ]]; then
    echo "${match}"
    return
  fi
  echo "Prometheus not installed. Run ./scripts/setup.sh" >&2
  return 1
}

get_grafana_server() {
  local tag home binary
  tag="$(_stack_platform_tag)"
  home="${STACK_TOOLS_DIR}/grafana-${STACK_GRAFANA_VERSION}"
  binary="${home}/bin/grafana-server"
  if [[ ! -x "${binary}" ]]; then
    binary="$(find "${STACK_TOOLS_DIR}" -path '*/bin/grafana-server' -type f -perm -111 2>/dev/null | head -n 1 || true)"
    if [[ -n "${binary}" ]]; then
      home="$(cd "$(dirname "${binary}")/../.." && pwd)"
    fi
  fi
  if [[ -z "${binary}" || ! -x "${binary}" ]]; then
    echo "Grafana not installed. Run ./scripts/install-tools.sh" >&2
    return 1
  fi
  echo "${binary}|${home}"
}

get_loki_binary() {
  local binary="${STACK_TOOLS_DIR}/loki/loki"
  if [[ -x "${binary}" ]]; then
    echo "${binary}"
    return
  fi
  binary="$(find "${STACK_TOOLS_DIR}/loki" -type f -perm -111 ! -name '*.exe' \( -name loki -o -name 'loki-*' \) 2>/dev/null | head -n 1 || true)"
  if [[ -n "${binary}" ]]; then
    echo "${binary}"
    return
  fi
  echo "Loki not installed. Run ./scripts/install-tools.sh" >&2
  return 1
}

stop_process_on_port() {
  local port="$1"
  if command -v fuser >/dev/null 2>&1; then
    fuser -k "${port}/tcp" >/dev/null 2>&1 || true
    return
  fi
  if command -v lsof >/dev/null 2>&1; then
    local pids
    pids="$(lsof -ti:"${port}" 2>/dev/null || true)"
    if [[ -n "${pids}" ]]; then
      echo "Stopping process on port ${port}..."
      kill -9 ${pids} 2>/dev/null || true
      sleep 0.3
    fi
  fi
}

stop_stack_process() {
  local name="$1"
  local pid_file="$2"
  local port="${3:-0}"
  if [[ -f "${pid_file}" ]]; then
    local proc_id
    proc_id="$(cat "${pid_file}" 2>/dev/null || true)"
    if [[ -n "${proc_id}" ]] && kill -0 "${proc_id}" 2>/dev/null; then
      echo "Stopping ${name} (PID ${proc_id})..."
      kill "${proc_id}" 2>/dev/null || true
      sleep 0.3
      kill -9 "${proc_id}" 2>/dev/null || true
    fi
    rm -f "${pid_file}"
  fi
  if [[ "${port}" -gt 0 ]]; then
    stop_process_on_port "${port}"
  fi
}

start_stack_process() {
  local name="$1"
  local pid_file="$2"
  local log_file="$3"
  shift 3
  stop_stack_process "${name}" "${pid_file}"
  start_detached_process "${pid_file}" "${log_file}" "${STACK_ROOT}" "$@"
}

start_detached_process() {
  local pid_file="$1"
  local log_file="$2"
  local work_dir="$3"
  shift 3
  mkdir -p "$(dirname "${log_file}")"
  if command -v setsid >/dev/null 2>&1; then
    setsid bash -c 'cd "$1" || exit 1; shift; exec "$@"' stack-runner "${work_dir}" "$@" >>"${log_file}" 2>&1 &
  else
    nohup bash -c 'cd "$1" || exit 1; shift; exec "$@"' stack-runner "${work_dir}" "$@" >>"${log_file}" 2>&1 &
  fi
  echo $! > "${pid_file}"
}

write_grafana_dashboard_provisioning() {
  local dash_path yml_path
  dash_path="$(cd "${STACK_ROOT}/grafana/dashboards" && pwd)"
  yml_path="${STACK_ROOT}/grafana/provisioning/dashboards/dashboards.yml"
  cat >"${yml_path}" <<EOF
apiVersion: 1

providers:
  - name: LLM Monitoring
    orgId: 1
    folder: LLM Observability
    type: file
    disableDeletion: false
    updateIntervalSeconds: 10
    allowUiUpdates: false
    options:
      path: ${dash_path}
EOF
}

sync_grafana_dashboards() {
  local source="${STACK_ROOT}/grafana/dashboards"
  local target="${STACK_DATA_DIR}/grafana/dashboards"
  mkdir -p "${target}"
  if [[ -d "${source}" ]]; then
    cp -f "${source}"/*.json "${target}/" 2>/dev/null || true
  fi
  write_grafana_dashboard_provisioning
}

grafana_env_export() {
  local custom_ini="${STACK_ROOT}/grafana/custom.ini"
  local graf_data="${STACK_DATA_DIR}/grafana"
  export GF_PATHS_PROVISIONING="${STACK_ROOT}/grafana/provisioning"
  export GF_PATHS_DATA="${graf_data}"
  export GF_PATHS_CONFIG="${custom_ini}"
  export GF_PATHS_LOGS="${graf_data}/log"
  export GF_SERVER_HTTP_PORT="3000"
  export GF_SERVER_DOMAIN="localhost"
  export GF_SERVER_ROOT_URL="http://127.0.0.1:3000/"
  export GF_SERVER_SERVE_FROM_SUB_PATH="false"
  export GF_SECURITY_ALLOW_EMBEDDING="true"
  export GF_SECURITY_CONTENT_SECURITY_POLICY="false"
  export GF_AUTH_ANONYMOUS_ENABLED="true"
  export GF_AUTH_ANONYMOUS_ORG_NAME="Main Org."
  export GF_AUTH_ANONYMOUS_ORG_ROLE="Admin"
  export GF_AUTH_DISABLE_LOGIN_FORM="false"
  export GF_SECURITY_ADMIN_USER="admin"
  export GF_SECURITY_ADMIN_PASSWORD="admin"
}

wait_grafana_ready() {
  local timeout_sec="${1:-90}"
  local deadline=$((SECONDS + timeout_sec))
  while (( SECONDS < deadline )); do
    if curl -sf "http://127.0.0.1:3000/api/health" 2>/dev/null | grep -Eq '"database"[[:space:]]*:[[:space:]]*"ok"'; then
      if curl -sf "http://127.0.0.1:3000/api/dashboards/uid/llm-all-models" 2>/dev/null | grep -Eq '"uid"[[:space:]]*:[[:space:]]*"llm-all-models"'; then
        echo "Grafana ready (dashboard llm-all-models provisioned)."
        return 0
      fi
    fi
    sleep 2
  done
  echo "Warning: Grafana did not confirm llm-all-models dashboard within ${timeout_sec}s."
  return 1
}

wait_loki_ready() {
  local timeout_sec="${1:-30}"
  local deadline=$((SECONDS + timeout_sec))
  while (( SECONDS < deadline )); do
    if curl -sf "http://127.0.0.1:3100/ready" 2>/dev/null | grep -q '^ready'; then
      echo "Loki ready."
      return 0
    fi
    sleep 1
  done
  echo "Warning: Loki did not report ready within ${timeout_sec}s."
  return 1
}

start_grafana_server() {
  local gf_line gf_binary gf_home gf_pid custom_ini
  gf_line="$(get_grafana_server)"
  gf_binary="${gf_line%%|*}"
  gf_home="${gf_line##*|}"
  gf_pid="${STACK_PID_DIR}/grafana.pid"
  custom_ini="${STACK_ROOT}/grafana/custom.ini"

  stop_stack_process "Grafana" "${gf_pid}" 3000
  sleep 1

  echo "Starting Grafana on :3000 (anonymous embed + dashboards)..."
  grafana_env_export
  mkdir -p "${GF_PATHS_DATA}" "${GF_PATHS_LOGS}" "${STACK_ROOT}/logs/stack"
  start_detached_process "${gf_pid}" "${STACK_ROOT}/logs/stack/grafana.log" "${gf_home}" \
    "${gf_binary}" server --homepath="${gf_home}" --config="${custom_ini}"
  wait_grafana_ready || true
}

apply_grafana_branding() {
  local script="${STACK_ROOT}/scripts/apply-grafana-branding.sh"
  if [[ -x "${script}" ]]; then
    bash "${script}"
  elif [[ -f "${script}" ]]; then
    bash "${script}"
  fi
}

sync_nse_portal_assets() {
  local src="${STACK_ROOT}/grafana/branding/nse-logo.png"
  local dest_dir="${STACK_ROOT}/nse-portal/assets"
  if [[ -f "${src}" ]]; then
    mkdir -p "${dest_dir}"
    cp -f "${src}" "${dest_dir}/nse-logo.png"
  fi
}

start_nse_portal() {
  local portal_dir="${STACK_ROOT}/nse-portal"
  if [[ ! -d "${portal_dir}" ]]; then
    echo "NSE portal folder missing; skipping."
    return
  fi
  sync_nse_portal_assets
  local portal_pid="${STACK_PID_DIR}/nse-portal.pid"
  local conda_python
  conda_python="$(get_conda_python)"
  export USE_SQLITE="${USE_SQLITE:-true}"
  export PYTHONPATH="${STACK_ROOT}"
  export NSE_PORTAL_URL="${NSE_PORTAL_URL:-http://127.0.0.1:3080}"
  export SIMULATE_GPU="${SIMULATE_GPU:-false}"

  echo "Starting NSE portal on :3080 (API + metrics + Grafana proxy)..."
  stop_stack_process "NSE Portal" "${portal_pid}" 3080
  mkdir -p "${STACK_ROOT}/logs/stack"
  start_detached_process "${portal_pid}" "${STACK_ROOT}/logs/stack/nse-portal.log" "${STACK_ROOT}" \
    "${conda_python}" "${portal_dir}/server.py"
}

test_prometheus_metrics() {
  local query="${1:-sum(llm_requests_total)}"
  local encoded uri
  encoded="$(python3 -c "import urllib.parse; print(urllib.parse.quote('${query}'))" 2>/dev/null || echo "${query}")"
  uri="http://localhost:9090/api/v1/query?query=${encoded}"
  curl -sf "${uri}" 2>/dev/null | grep -q '"result":\[' && return 0
  return 1
}

invoke_python_script() {
  local rel="$1"
  local script_path="${STACK_ROOT}/${rel}"
  if initialize_conda; then
    conda run -n "${STACK_ENV_NAME}" python "${script_path}"
    return
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 "${script_path}"
    return
  fi
  echo "Neither conda nor python3 found." >&2
  exit 1
}
