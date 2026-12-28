import ast
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_all_yaml_documents_parse():
    for path in ROOT.rglob("*.yaml"):
        if ".dvc" in path.parts:
            continue
        list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    for path in ROOT.rglob("*.yml"):
        list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
    dependabot = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    docker_update = next(
        update for update in dependabot["updates"] if update["package-ecosystem"] == "docker"
    )
    assert {
        "dependency-name": "python",
        "versions": [">=3.13"],
    } in docker_update["ignore"]


def test_dvc_covers_model_lifecycle():
    pipeline = yaml.safe_load((ROOT / "dvc.yaml").read_text())
    assert {"generate_data", "train", "validate_onnx", "benchmark", "drift"} <= set(
        pipeline["stages"]
    )
    outputs = {
        next(iter(output)): next(iter(output.values()))
        for output in pipeline["stages"]["train"]["outs"]
        if isinstance(output, dict)
    }
    assert outputs["models/registry.json"]["persist"] is True
    assert outputs["models/releases"]["persist"] is True
    dvcignore = (ROOT / ".dvcignore").read_text(encoding="utf-8")
    assert "__pycache__/" in dvcignore
    assert "*.py[cod]" in dvcignore


def test_airflow_dag_syntax():
    path = ROOT / "airflow/dags/retraining_dag.py"
    ast.parse(path.read_text(encoding="utf-8"))


def test_terraform_module_contract():
    modules = {path.name for path in (ROOT / "infrastructure/modules").iterdir() if path.is_dir()}
    assert modules == {"network", "kubernetes", "storage", "monitoring"}
    variables = (ROOT / "infrastructure/modules/kubernetes/variables.tf").read_text(
        encoding="utf-8"
    )
    assert 'default = "1.35"' in variables
    kubernetes_resources = (ROOT / "infrastructure/modules/kubernetes/main.tf").read_text(
        encoding="utf-8"
    )
    assert kubernetes_resources.count("subnet_id = var.subnet_ids[var.primary_zone]") == 1
    assert (
        kubernetes_resources.count("subnet_ids         = [var.subnet_ids[local.node_group_zone]]")
        == 2
    )
    assert kubernetes_resources.count("zone = local.node_group_zone") == 2
    assert kubernetes_resources.count("type = var.cpu_disk_type") == 1
    assert 'default     = "network-ssd"' in variables
    staging_variables = (ROOT / "infrastructure/environments/staging/variables.tf").read_text(
        encoding="utf-8"
    )
    assert 'default     = "ru-central1-d"' in staging_variables
    assert 'default     = "network-hdd"' in staging_variables
    for environment in ["staging", "production"]:
        text = (ROOT / f"infrastructure/environments/{environment}/versions.tf").read_text()
        assert 'backend "s3"' in text
        assert f'"{environment}/terraform.tfstate"' in text


def test_loki_single_binary_uses_sidecar_rules_and_bounded_resources():
    monitoring = (ROOT / "infrastructure/modules/monitoring/main.tf").read_text(encoding="utf-8")
    assert "lokiCanary   = { enabled = false }" in monitoring
    assert "test         = { enabled = false }" in monitoring
    assert "resultsCache = { enabled = false }" in monitoring
    assert "chunksCache  = { enabled = false }" in monitoring
    assert "extraObjects = [{" in monitoring
    assert 'labels = { loki_rule = "1" }' in monitoring
    assert monitoring.count('"credit-scoring.yml" = <<-EOT') == 1
    assert "rules = {" not in monitoring
    assert 'requests = { cpu = "100m", memory = "256Mi" }' in monitoring


def test_alertmanager_webhook_is_optional_sensitive_and_https():
    module_variables = (ROOT / "infrastructure/modules/monitoring/variables.tf").read_text(
        encoding="utf-8"
    )
    monitoring = (ROOT / "infrastructure/modules/monitoring/main.tf").read_text(encoding="utf-8")
    assert 'regex("^https://", var.alert_webhook_url)' in module_variables
    assert "sensitive   = true" in module_variables
    assert "url           = var.alert_webhook_url" in monitoring
    assert 'configSecret = "alertmanager-kube-prometheus-stack-alertmanager"' in monitoring
    assert '{ name = "null" },' in monitoring
    for environment in ["staging", "production"]:
        root = ROOT / f"infrastructure/environments/{environment}"
        variables = (root / "variables.tf").read_text(encoding="utf-8")
        main = (root / "main.tf").read_text(encoding="utf-8")
        assert 'variable "alert_webhook_url"' in variables
        assert "sensitive   = true" in variables
        assert "alert_webhook_url      = var.alert_webhook_url" in main


def test_frontend_has_no_dead_anchor_placeholders():
    html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html
    assert 'href="#"' not in html
    for anchor in ["scoring", "operations", "architecture", "main"]:
        assert f'id="{anchor}"' in html
