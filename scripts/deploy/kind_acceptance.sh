#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
NAMESPACE=credit-scoring-staging
CLUSTER_NAME="${KIND_CLUSTER_NAME:-credit-scoring-ci}"
API_KEY=kind-acceptance-key
REPORT=reports/evidence/kubernetes-kind.json
PORT_FORWARD_PID=""

cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "$PORT_FORWARD_PID" ]]; then
    kill "$PORT_FORWARD_PID" >/dev/null 2>&1 || true
  fi
  if [[ "$status" -ne 0 ]] && kubectl get namespace "$NAMESPACE" >/dev/null 2>&1; then
    kubectl -n "$NAMESPACE" get pods -o wide || true
    kubectl -n "$NAMESPACE" logs deployment/credit-scoring-api --tail=120 || true
    kubectl -n "$NAMESPACE" logs -l app=credit-scoring-frontend --tail=120 --prefix=true || true
    kubectl -n "$NAMESPACE" describe pods -l app=credit-scoring-frontend || true
  fi
  exit "$status"
}
trap cleanup EXIT

command -v kind >/dev/null || { echo 'kind is required' >&2; exit 1; }
command -v kubectl >/dev/null || { echo 'kubectl is required' >&2; exit 1; }
command -v docker >/dev/null || { echo 'docker is required' >&2; exit 1; }

docker build -f deployment/docker/Dockerfile.backend -t local/credit-scoring-backend:kind .
docker build -f deployment/docker/Dockerfile.frontend -t local/credit-scoring-frontend:kind .
kind load docker-image --name "$CLUSTER_NAME" local/credit-scoring-backend:kind
kind load docker-image --name "$CLUSTER_NAME" local/credit-scoring-frontend:kind

# ServiceMonitor CRD нужен только для применения полного overlay в чистом kind.
kubectl apply -f https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/v0.79.2/example/prometheus-operator-crd/monitoring.coreos.com_servicemonitors.yaml
kubectl apply -f https://raw.githubusercontent.com/prometheus-operator/prometheus-operator/v0.79.2/example/prometheus-operator-crd/monitoring.coreos.com_prometheusrules.yaml
kubectl apply -k deployment/kubernetes/overlays/staging
kubectl -n "$NAMESPACE" create secret docker-registry ghcr-pull-secret \
  --docker-server=ghcr.io --docker-username=kind --docker-password=not-used \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NAMESPACE" create secret generic credit-scoring-secrets \
  --from-literal=API_KEY="$API_KEY" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NAMESPACE" set image deployment/credit-scoring-api api=local/credit-scoring-backend:kind
kubectl -n "$NAMESPACE" set image deployment/credit-scoring-frontend frontend=local/credit-scoring-frontend:kind

kubectl -n "$NAMESPACE" rollout status deployment/redis --timeout=240s
kubectl -n "$NAMESPACE" rollout status deployment/credit-scoring-api --timeout=300s
kubectl -n "$NAMESPACE" rollout status deployment/credit-scoring-frontend --timeout=240s
kubectl -n "$NAMESPACE" get hpa credit-scoring-api
kubectl -n "$NAMESPACE" get networkpolicy redis-allow-backend

kubectl -n "$NAMESPACE" port-forward service/credit-scoring-api 18000:8000 >/tmp/credit-scoring-kind-port-forward.log 2>&1 &
PORT_FORWARD_PID=$!
ready=false
for _ in {1..30}; do
  if curl -fsS http://localhost:18000/health/ready >/dev/null; then
    ready=true
    break
  fi
  sleep 2
done
[[ "$ready" == true ]] || { cat /tmp/credit-scoring-kind-port-forward.log; exit 1; }
python scripts/deploy/smoke_test.py --url http://localhost:18000 --api-key "$API_KEY"

mkdir -p reports/evidence
python - <<'PY'
import json
from datetime import UTC, datetime
from pathlib import Path

report = {
    "created_at": datetime.now(UTC).isoformat(),
    "environment": "kind",
    "managed_kubernetes": False,
    "status": "passed",
    "kubernetes_rollout": True,
    "smoke": True,
    "hpa_configured": True,
    "redis_network_policy": True,
    "note": "Ephemeral Kubernetes integration evidence; not Managed Cloud evidence.",
}
Path("reports/evidence/kubernetes-kind.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps(report, ensure_ascii=False, indent=2))
PY
