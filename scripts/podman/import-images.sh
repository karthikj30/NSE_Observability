#!/usr/bin/env bash
# Load exported images on a new machine (no internet required).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "${SCRIPT_DIR}/lib.sh"

ARCHIVE="${1:-llm-monitoring-images.tar}"

if [[ ! -f "${ARCHIVE}" ]]; then
  echo "Archive not found: ${ARCHIVE}" >&2
  exit 1
fi

require_podman

echo "Loading images from ${ARCHIVE} ..."
podman load -i "${ARCHIVE}"

echo "Done. Start stack with: ./scripts/podman/up.sh"
