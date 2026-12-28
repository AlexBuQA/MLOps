import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_validation_requires_actual_device_measurements():
    module = load_module(
        "benchmark_instance_test", ROOT / "scripts/model_training/benchmark_instance.py"
    )
    cpu_report = {
        "benchmarks": {
            "cpu": {
                runtime: [{"batch_size": 1, "repetitions": 30}]
                for runtime in ["pytorch", "onnx", "onnx_int8"]
            }
        }
    }
    module.validate_report(cpu_report, "cpu")
    with pytest.raises(ValueError, match="GPU"):
        module.validate_report(cpu_report, "gpu")
    gpu_report = {"benchmarks": {"gpu": cpu_report["benchmarks"]["cpu"]}}
    module.validate_report(gpu_report, "gpu")


def test_external_notification_requires_receiver_evidence(tmp_path):
    module = load_module("observability_test", ROOT / "scripts/monitoring/verify_observability.py")
    assert module.notification_received(None) is False
    evidence = tmp_path / "notification.json"
    evidence.write_text(json.dumps({"received": False, "alertname": "CreditScoringAcceptanceTest"}))
    assert module.notification_received(evidence) is False
    evidence.write_text(json.dumps({"received": True, "alertname": "CreditScoringAcceptanceTest"}))
    assert module.notification_received(evidence) is True
    assert "external_notification_verified" in module.required_checks(True, evidence)
    receiver = load_module(
        "notification_receiver_test", ROOT / "scripts/monitoring/notification_receiver.py"
    )
    payload = {
        "alerts": [
            {"status": "firing", "labels": {"alertname": "CreditScoringAcceptanceTest"}},
            {"status": "resolved", "labels": {"alertname": "CreditScoringAcceptanceTest"}},
        ]
    }
    assert receiver.accepted_alertnames(payload) == ["CreditScoringAcceptanceTest"]


def test_acceptance_is_pending_without_external_evidence(tmp_path):
    module = load_module("acceptance_test", ROOT / "scripts/deploy/collect_acceptance.py")
    checks = module.evaluate(tmp_path, github_actions=False)
    assert checks["cloud_cpu_benchmark"] is False
    assert checks["gpu_benchmark"] is False
    assert checks["github_actions_run"] is False
    assert not all(checks.values())


def test_acceptance_requires_complete_evidence(tmp_path):
    module = load_module("acceptance_full_test", ROOT / "scripts/deploy/collect_acceptance.py")
    evidence = tmp_path / "reports/evidence"
    evidence.mkdir(parents=True)
    for environment in ["staging", "production"]:
        (evidence / f"cloud-{environment}.json").write_text(
            json.dumps(
                {
                    "terraform_plan": True,
                    "terraform_apply": True,
                    "kubernetes_rollout": True,
                    "smoke": True,
                    "hpa_configured": True,
                    "redis_network_policy": True,
                }
            )
        )
    observability_checks = {
        key: True
        for key in [
            "prometheus_metrics",
            "loki_logs",
            "alertmanager_reachable",
            "test_alert_accepted",
            "external_notification_verified",
        ]
    }
    (evidence / "observability-production.json").write_text(
        json.dumps({"environment": "production", "checks": observability_checks})
    )
    instances = tmp_path / "reports/instances"
    instances.mkdir()
    for name, device, provider in [("cloud-cpu", "cpu", "yandex"), ("cloud-gpu", "gpu", "yandex")]:
        (instances / f"{name}.json").write_text(
            json.dumps({"cloud_provider": provider, "benchmarks": {device: {"onnx": [{}]}}})
        )
    (tmp_path / "reports/airflow_task_test.json").write_text(
        json.dumps({"status": "passed", "successful_tasks": [str(index) for index in range(11)]})
    )
    checks = module.evaluate(tmp_path, github_actions=True)
    assert all(checks.values()), checks
    (evidence / "kubernetes-kind.json").write_text(
        json.dumps(
            {
                "status": "passed",
                "environment": "kind",
                "managed_kubernetes": False,
                "kubernetes_rollout": True,
                "smoke": True,
                "hpa_configured": True,
                "redis_network_policy": True,
            }
        )
    )
    (evidence / "observability-local.json").write_text(
        json.dumps({"status": "passed", "environment": "local", "checks": observability_checks})
    )
    assert module.integration_evidence(tmp_path) == {
        "kubernetes_kind": True,
        "observability_local": True,
    }
    (evidence / "observability-production.json").write_text(
        json.dumps({"environment": "local", "checks": observability_checks})
    )
    local_checks = module.evaluate(tmp_path, github_actions=True)
    assert local_checks["prometheus_metrics"] is False
    assert local_checks["external_notification_verified"] is False


def test_cloud_apply_and_workflow_are_explicit():
    script = (ROOT / "scripts/deploy/cloud_acceptance.sh").read_text(encoding="utf-8")
    assert 'APPLY="${APPLY:-false}"' in script
    assert 'CONFIRM_APPLY="${CONFIRM_APPLY:-NO}"' in script
    assert 'CONFIRM_APPLY}" != "YES"' in script
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/external-acceptance.yml").read_text(encoding="utf-8")
    )
    assert {
        "cloud-staging",
        "cloud-production",
        "observability",
        "cloud-cpu-benchmark",
        "gpu-benchmark",
        "finalize",
    } <= set(workflow["jobs"])
    cpu_job = workflow["jobs"]["cloud-cpu-benchmark"]
    assert cpu_job["runs-on"] == "ubuntu-latest"
    assert "--device cpu" in cpu_job["steps"][3]["run"]
    assert "--cloud-provider github-actions" in cpu_job["steps"][3]["run"]
    assert "cloud-cpu-benchmark" in workflow["jobs"]["finalize"]["needs"]
    assert workflow["jobs"]["gpu-benchmark"]["runs-on"] == ["self-hosted", "gpu"]
    ci = yaml.safe_load((ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8"))
    assert {"integration-kubernetes", "integration-observability"} <= set(ci["jobs"])
    assert "integration-kubernetes" in ci["jobs"]["deploy-staging"]["needs"]
    assert "integration-observability" in ci["jobs"]["deploy-staging"]["needs"]
    for name in ["ci-cd.yml", "external-acceptance.yml"]:
        text = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
        assert "actions/setup-kubectl@v4" not in text
        assert "azure/setup-kubectl@v4" in text
    kind_script = (ROOT / "scripts/deploy/kind_acceptance.sh").read_text(encoding="utf-8")
    assert '"managed_kubernetes": False' in kind_script
    assert "rollout status deployment/credit-scoring-api" in kind_script
    assert "monitoring.coreos.com_prometheusrules.yaml" in kind_script
    observability_script = (ROOT / "scripts/monitoring/observability_acceptance.sh").read_text(
        encoding="utf-8"
    )
    assert "--environment local" in observability_script
    assert "--notification-evidence" in observability_script
    assert "chmod 0777 logs" in observability_script
    assert "logs --tail=160 backend" in observability_script
