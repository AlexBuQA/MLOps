#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.acceptance.yml)
REPORT=reports/evidence/observability-local.json
RECEIPT=reports/evidence/notification.json

cleanup() {
  local status=$?
  trap - EXIT
  if [[ "$status" -ne 0 ]]; then
    "${COMPOSE[@]}" ps || true
    "${COMPOSE[@]}" logs --tail=160 backend || true
  fi
  "${COMPOSE[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

mkdir -p logs reports/evidence
# Linux runners preserve host ownership; container UID 10001 must write application logs.
chmod 0777 logs
rm -f "$REPORT" "$RECEIPT"
"${COMPOSE[@]}" up -d --build \
  backend redis prometheus alertmanager loki promtail notification-receiver

wait_http() {
  local url="$1"
  for _ in {1..45}; do
    if curl -fsS "$url" >/dev/null; then
      return 0
    fi
    sleep 2
  done
  echo "Service is not ready: $url" >&2
  "${COMPOSE[@]}" logs --tail=120
  return 1
}

wait_http http://localhost:8000/health/ready
wait_http http://localhost:9090/-/ready
wait_http http://localhost:3100/ready
wait_http http://localhost:9093/-/ready
python scripts/deploy/smoke_test.py --url http://localhost:8000

passed=false
for _ in {1..12}; do
  if python scripts/monitoring/verify_observability.py \
    --prometheus http://localhost:9090 \
    --loki http://localhost:3100 \
    --alertmanager http://localhost:9093 \
    --notification-evidence "$RECEIPT" \
    --environment local \
    --output "$REPORT" \
    --send-test-alert; then
    passed=true
    break
  fi
  sleep 5
done

if [[ "$passed" != true ]]; then
  "${COMPOSE[@]}" logs --tail=120
  exit 1
fi
