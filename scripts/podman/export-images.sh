#!/usr/bin/env bash
# Export all stack images to a single tarball for offline transfer.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman

OUT="${1:-llm-monitoring-images.tar}"
IMAGE_TAG="${LLM_MONITORING_IMAGE:-llm-monitoring-python:latest}"

IMAGES=(
  "${IMAGE_TAG}"
  "docker.io/library/postgres:16-alpine"
  "docker.io/ollama/ollama:latest"
  "docker.io/prom/prometheus:v3.12.0"
  "docker.io/grafana/grafana:11.4.0"
)

echo "Saving images to ${OUT} ..."
podman save -o "${OUT}" "${IMAGES[@]}"

echo ""
echo "Transfer ${OUT} to the target machine, then run:"
echo "  ./scripts/podman/import-images.sh ${OUT}"
echo "  ./scripts/podman/up.sh"
