#!/usr/bin/env bash
# Copy NSE branding assets into the portable Grafana install (OSS PoC).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/stack.sh
source "${SCRIPT_DIR}/lib/stack.sh"

branding_dir="${STACK_ROOT}/grafana/branding"
if [[ ! -d "${branding_dir}" ]]; then
  echo "Missing branding folder: ${branding_dir}" >&2
  exit 1
fi

gf_line="$(get_grafana_server)"
gf_home="${gf_line##*|}"
img_dir="${gf_home}/public/img"
public_dir="${gf_home}/public"
mkdir -p "${img_dir}"

nse_png="${branding_dir}/nse-logo.png"
if [[ -f "${nse_png}" ]]; then
  cp -f "${nse_png}" "${img_dir}/nse-logo.png"
  cp -f "${nse_png}" "${img_dir}/fav32.png"
  echo "Branding: nse-logo.png -> public/img/nse-logo.png, fav32.png"
  menu_logo="${branding_dir}/grafana_menu_logo.svg"
  if [[ -f "${menu_logo}" ]]; then
    cp -f "${menu_logo}" "${img_dir}/grafana_icon.svg"
    cp -f "${menu_logo}" "${img_dir}/grafana_mask_icon.svg"
    echo "Branding: grafana_menu_logo.svg -> grafana_icon.svg"
  fi
else
  cp -f "${branding_dir}/nse-icon.svg" "${img_dir}/grafana_icon.svg"
  cp -f "${branding_dir}/nse-icon.svg" "${img_dir}/grafana_mask_icon.svg"
  cp -f "${branding_dir}/nse-logo.svg" "${img_dir}/nse_logo.svg"
  echo "Branding: SVG assets copied to public/img/"
fi

cp -f "${branding_dir}/nse-custom.css" "${public_dir}/nse-branding.css"
echo "Branding: nse-custom.css -> public/nse-branding.css"

index_path="${public_dir}/views/index.html"
[[ -f "${index_path}" ]] || index_path="${public_dir}/index.html"
if [[ -f "${index_path}" ]] && ! grep -q 'nse-branding.css' "${index_path}"; then
  sed -i.bak 's|</head>|  <link rel="stylesheet" href="../nse-branding.css" />\n</head>|' "${index_path}" 2>/dev/null || \
    sed -i '' 's|</head>|  <link rel="stylesheet" href="../nse-branding.css" />\n</head>|' "${index_path}"
  rm -f "${index_path}.bak"
  echo "Injected NSE stylesheet into $(basename "${index_path}")"
fi

echo "NSE Grafana branding applied."
