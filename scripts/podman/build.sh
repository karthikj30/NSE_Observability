#!/usr/bin/env bash
# Build the custom Python image and pull upstream service images.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

cd "${PODMAN_ROOT}"
require_podman

if [[ ! -f .env && -f .env.example ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

IMAGE_TAG="${LLM_MONITORING_IMAGE:-llm-monitoring-python:latest}"

echo "Building ${IMAGE_TAG} (podman build)..."
podman build -t "${IMAGE_TAG}" -f Containerfile .

echo "Pulling upstream images (postgres, ollama, prometheus, grafana)..."
run_compose pull postgres ollama prometheus grafana

echo ""
echo "Build complete."
echo "Start stack: ./scripts/podman/up.sh"
echo "Pull models: ./scripts/podman/pull-models.sh"
