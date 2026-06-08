#!/usr/bin/env bash
# Fire many Ollama requests in parallel (per project API key).
set -euo pipefail
COUNT_PER_KEY="${1:-5}"
BASE="${BASE:-http://localhost:8000}"

if ! curl -sf "${BASE}/health" >/dev/null 2>&1; then
  echo "Exporter not running. Start stack: ./scripts/start-stack.sh"
  exit 1
fi

keys=(
  "sk-tiny-A-1|tinyllama|Project A"
  "sk-tiny-B-2|tinyllama|Project B"
  "sk-phi3-C-1|phi3:mini|Project C"
  "sk-phi3-D-2|phi3:mini|Project D"
)

ok=0
skip=0
fail=0
total=$(( ${#keys[@]} * COUNT_PER_KEY ))
echo "Sending ${total} requests (${COUNT_PER_KEY} per key) to ${BASE} ..."

for row in "${keys[@]}"; do
  IFS='|' read -r api_key model project <<<"${row}"
  for ((i = 1; i <= COUNT_PER_KEY; i++)); do
    prompt="Bulk test ${project} #${i} at $(date -Iseconds)"
    body="{\"model\":\"${model}\",\"prompt\":\"${prompt}\"}"
    if out="$(curl -sf -X POST "${BASE}/generate" \
      -H "X-API-Key: ${api_key}" \
      -H "Content-Type: application/json" \
      -d "${body}" \
      --max-time 300 2>&1)"; then
      ok=$((ok + 1))
      echo "  OK ${project} #${i}"
    else
      if echo "${out}" | grep -qiE 'disabled|403|401|invalid'; then
        skip=$((skip + 1))
        echo "  SKIP ${project} #${i}"
      else
        fail=$((fail + 1))
        echo "  FAIL ${project} #${i}: ${out}"
      fi
    fi
  done &
done
wait

echo ""
echo "Done: ${ok} ok, ${skip} skipped (disabled/invalid key), ${fail} failed."
echo "Models tab (Grafana): http://localhost:3080"
