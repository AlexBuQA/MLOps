#!/usr/bin/env bash
set -euo pipefail
NAMESPACE="${1:-credit-scoring}"
URL="${2:-http://localhost:8000}"
rollback_canary() {
  echo "Canary failed: returning 100% traffic to active" >&2
  kubectl patch virtualservice credit-scoring -n "${NAMESPACE}" --type=json \
    -p='[{"op":"replace","path":"/spec/http/0/route/0/weight","value":100},{"op":"replace","path":"/spec/http/0/route/1/weight","value":0}]' || true
}
trap rollback_canary ERR
for WEIGHT in 10 25 50 100; do
  ACTIVE=$((100 - WEIGHT))
  kubectl patch virtualservice credit-scoring -n "${NAMESPACE}" --type=json \
    -p="[{\"op\":\"replace\",\"path\":\"/spec/http/0/route/0/weight\",\"value\":${ACTIVE}},{\"op\":\"replace\",\"path\":\"/spec/http/0/route/1/weight\",\"value\":${WEIGHT}}]"
  sleep 20
  python scripts/deploy/smoke_test.py --url "${URL}"
  echo "Canary weight ${WEIGHT}% passed"
done
trap - ERR
