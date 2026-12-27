#!/usr/bin/env python3
"""Собирает внешние evidence и выставляет complete только при полном наборе."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate(root: Path, github_actions: bool) -> dict:
    evidence_dir = root / "reports/evidence"
    checks = {}
    for environment in ["staging", "production"]:
        cloud = load_json(evidence_dir / f"cloud-{environment}.json")
        for key in ["terraform_plan", "terraform_apply", "kubernetes_rollout", "smoke"]:
            checks[f"{environment}_{key}"] = cloud.get(key) is True
        checks[f"{environment}_hpa"] = cloud.get("hpa_configured") is True
        checks[f"{environment}_redis_policy"] = cloud.get("redis_network_policy") is True

    instances = [
        load_json(path) for path in (root / "reports/instances").glob("*.json") if path.is_file()
    ]
    checks["cloud_cpu_benchmark"] = any(
        item.get("cloud_provider") and item.get("benchmarks", {}).get("cpu") for item in instances
    )
    checks["gpu_benchmark"] = any(item.get("benchmarks", {}).get("gpu") for item in instances)

    observability = load_json(evidence_dir / "observability-production.json")
    observed = (
        observability.get("checks", {}) if observability.get("environment") == "production" else {}
    )
    for key in [
        "prometheus_metrics",
        "loki_logs",
        "alertmanager_reachable",
        "test_alert_accepted",
        "external_notification_verified",
    ]:
        checks[key] = observed.get(key) is True

    airflow = load_json(root / "reports/airflow_task_test.json")
    checks["airflow_pipeline"] = (
        airflow.get("status") == "passed" and len(airflow.get("successful_tasks", [])) >= 11
    )
    checks["github_actions_run"] = github_actions
    return checks


def integration_evidence(root: Path) -> dict:
    evidence_dir = root / "reports/evidence"
    kubernetes = load_json(evidence_dir / "kubernetes-kind.json")
    observability = load_json(evidence_dir / "observability-local.json")
    observed = observability.get("checks", {})
    return {
        "kubernetes_kind": (
            kubernetes.get("status") == "passed"
            and kubernetes.get("environment") == "kind"
            and kubernetes.get("managed_kubernetes") is False
            and all(
                kubernetes.get(key) is True
                for key in ["kubernetes_rollout", "smoke", "hpa_configured", "redis_network_policy"]
            )
        ),
        "observability_local": (
            observability.get("status") == "passed"
            and observability.get("environment") == "local"
            and all(
                observed.get(key) is True
                for key in [
                    "prometheus_metrics",
                    "loki_logs",
                    "alertmanager_reachable",
                    "test_alert_accepted",
                    "external_notification_verified",
                ]
            )
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--allow-pending", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    github_actions = os.getenv("GITHUB_ACTIONS") == "true" and bool(os.getenv("GITHUB_RUN_ID"))
    checks = evaluate(root, github_actions)
    missing = [name for name, passed in checks.items() if not passed]
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "status": "complete" if not missing else "pending_external_evidence",
        "maximal_criteria_evidence_complete": not missing,
        "checks": checks,
        "missing_evidence": missing,
        "integration_evidence": integration_evidence(root),
        "github_run_id": os.getenv("GITHUB_RUN_ID", ""),
        "github_run_url": os.getenv("GITHUB_RUN_URL", ""),
    }
    output = args.output or root / "reports/evidence/final_acceptance.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if missing and not args.allow_pending:
        raise SystemExit("Не хватает фактических evidence: " + ", ".join(missing))


if __name__ == "__main__":
    main()
