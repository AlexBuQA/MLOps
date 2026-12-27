#!/usr/bin/env bash
# Фактическая cloud acceptance: plan, optional explicit apply, rollout, HPA, policy и smoke.
set -euo pipefail

ENVIRONMENT="${1:-}"
if [[ "${ENVIRONMENT}" != "staging" && "${ENVIRONMENT}" != "production" ]]; then
  echo "Использование: bash scripts/deploy/cloud_acceptance.sh staging|production" >&2
  exit 2
fi
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TF_DIR="${ROOT}/infrastructure/environments/${ENVIRONMENT}"
REPORT_PATH="${REPORT_PATH:-${ROOT}/reports/evidence/cloud-${ENVIRONMENT}.json}"
SERVICE_URL="${SERVICE_URL:?Задайте SERVICE_URL для smoke test}"
APPLY="${APPLY:-false}"
CONFIRM_APPLY="${CONFIRM_APPLY:-NO}"
PLAN_FILE="$(mktemp)"
trap 'rm -f "${PLAN_FILE}"' EXIT

for command in terraform kubectl python3; do
  command -v "${command}" >/dev/null || { echo "Не найден ${command}" >&2; exit 1; }
done

terraform -chdir="${TF_DIR}" init -input=false
terraform -chdir="${TF_DIR}" plan -input=false -out="${PLAN_FILE}"
if [[ "${APPLY}" == "true" ]]; then
  if [[ "${CONFIRM_APPLY}" != "YES" ]]; then
    echo "Для apply требуется APPLY=true и CONFIRM_APPLY=YES" >&2
    exit 1
  fi
  terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${PLAN_FILE}"
fi

kubectl -n "credit-scoring-${ENVIRONMENT}" rollout status deployment/credit-scoring-api --timeout=300s
kubectl -n "credit-scoring-${ENVIRONMENT}" rollout status deployment/credit-scoring-frontend --timeout=300s
kubectl -n "credit-scoring-${ENVIRONMENT}" get hpa credit-scoring-api -o jsonpath='{.spec.minReplicas}{"/"}{.spec.maxReplicas}'
kubectl -n "credit-scoring-${ENVIRONMENT}" get networkpolicy redis-allow-backend
python3 "${ROOT}/scripts/deploy/smoke_test.py" --url "${SERVICE_URL}" --api-key "${API_KEY:-}"

mkdir -p "$(dirname "${REPORT_PATH}")"
ENVIRONMENT="${ENVIRONMENT}" APPLY="${APPLY}" REPORT_PATH="${REPORT_PATH}" python3 - <<'PY'
import json
import os
from datetime import UTC, datetime
from pathlib import Path

report = {
    "created_at": datetime.now(UTC).isoformat(),
    "environment": os.environ["ENVIRONMENT"],
    "terraform_plan": True,
    "terraform_apply": os.environ["APPLY"] == "true",
    "kubernetes_rollout": True,
    "hpa_configured": True,
    "redis_network_policy": True,
    "smoke": True,
}
Path(os.environ["REPORT_PATH"]).write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False, indent=2))
PY
