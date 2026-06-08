#!/usr/bin/env bash
# Download portable Prometheus and Grafana binaries (no Docker required).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

mkdir -p "${STACK_TOOLS_DIR}"

download() {
  local url="$1"
  local dest="$2"
  if [[ -f "${dest}" ]]; then
    echo "  Using cached $(basename "${dest}")"
    return
  fi
  echo "  Downloading $(basename "${dest}")..."
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL -o "${dest}" "${url}"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "${dest}" "${url}"
  else
    echo "Install curl or wget to download tools." >&2
    exit 1
  fi
}

extract_archive() {
  local archive="$1"
  local dest="$2"
  rm -rf "${dest}"
  mkdir -p "${dest}"
  case "${archive}" in
    *.tar.gz|*.tgz)
      tar -xzf "${archive}" -C "${dest}"
      ;;
    *.zip)
      if command -v unzip >/dev/null 2>&1; then
        unzip -q "${archive}" -d "${dest}"
      else
        echo "unzip required for ${archive}" >&2
        exit 1
      fi
      ;;
    *)
      echo "Unsupported archive: ${archive}" >&2
      exit 1
      ;;
  esac
}

install_prometheus() {
  local tag dest_dir binary archive url extract_root inner
  tag="$(_stack_platform_tag)"
  dest_dir="${STACK_TOOLS_DIR}/prometheus-${STACK_PROMETHEUS_VERSION}.${tag}"
  binary="${dest_dir}/prometheus"
  if [[ -x "${binary}" ]]; then
    echo "Prometheus already installed at ${dest_dir}"
    return
  fi
  archive="${STACK_TOOLS_DIR}/prometheus-${STACK_PROMETHEUS_VERSION}.${tag}.tar.gz"
  url="https://github.com/prometheus/prometheus/releases/download/v${STACK_PROMETHEUS_VERSION}/prometheus-${STACK_PROMETHEUS_VERSION}.${tag}.tar.gz"
  echo "Downloading Prometheus ${STACK_PROMETHEUS_VERSION}..."
  download "${url}" "${archive}"
  extract_root="${STACK_TOOLS_DIR}/_extract-prom"
  extract_archive "${archive}" "${extract_root}"
  inner="$(find "${extract_root}" -maxdepth 1 -mindepth 1 -type d | head -n 1)"
  rm -rf "${dest_dir}"
  mv "${inner}" "${dest_dir}"
  rm -rf "${extract_root}" "${archive}"
  chmod +x "${binary}"
  echo "Prometheus installed: ${binary}"
}

install_grafana() {
  local tag dest_dir server archive url extract_root inner
  tag="$(_stack_platform_tag)"
  dest_dir="${STACK_TOOLS_DIR}/grafana-${STACK_GRAFANA_VERSION}"
  server="${dest_dir}/bin/grafana-server"
  if [[ -x "${server}" ]]; then
    echo "Grafana already installed at ${dest_dir}"
    return
  fi
  archive="${STACK_TOOLS_DIR}/grafana-${STACK_GRAFANA_VERSION}.${tag}.tar.gz"
  url="https://dl.grafana.com/oss/release/grafana-${STACK_GRAFANA_VERSION}.${tag}.tar.gz"
  echo "Downloading Grafana ${STACK_GRAFANA_VERSION}..."
  download "${url}" "${archive}"
  extract_root="${STACK_TOOLS_DIR}/_extract-grafana"
  extract_archive "${archive}" "${extract_root}"
  inner="$(find "${extract_root}" -maxdepth 1 -mindepth 1 -type d | head -n 1)"
  if [[ ! -x "${inner}/bin/grafana-server" ]]; then
    inner="$(dirname "$(find "${extract_root}" -name grafana-server -type f | head -n 1)")/.."
    inner="$(cd "${inner}" && pwd)"
  fi
  rm -rf "${dest_dir}"
  mv "${inner}" "${dest_dir}"
  rm -rf "${extract_root}"
  chmod +x "${server}"
  echo "Grafana installed: ${server}"
}

install_prometheus
install_grafana
echo ""
echo "Tools ready under ${STACK_TOOLS_DIR}"
