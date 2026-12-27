#!/usr/bin/env bash
set -euo pipefail
NAMESPACE="${1:-credit-scoring}"
DEPLOYMENT="${2:-credit-scoring-api}"
kubectl rollout undo "deployment/${DEPLOYMENT}" -n "${NAMESPACE}"
kubectl rollout status "deployment/${DEPLOYMENT}" -n "${NAMESPACE}" --timeout=180s
kubectl get pods -n "${NAMESPACE}" -l app=credit-scoring-api -o wide
