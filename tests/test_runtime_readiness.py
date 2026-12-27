import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_redis_has_backend_ingress_network_policy():
    policies = list(
        yaml.safe_load_all(
            (ROOT / "deployment/kubernetes/base/network-policy.yaml").read_text(encoding="utf-8")
        )
    )
    redis_policy = next(
        policy
        for policy in policies
        if policy
        and policy["kind"] == "NetworkPolicy"
        and policy["spec"].get("podSelector", {}).get("matchLabels") == {"app": "redis"}
        and policy["spec"].get("ingress")
    )
    ingress = redis_policy["spec"]["ingress"][0]
    assert ingress["from"][0]["podSelector"]["matchLabels"] == {"app": "credit-scoring-api"}
    assert ingress["ports"] == [{"protocol": "TCP", "port": 6379}]


def test_trainer_output_directories_are_writable():
    dockerfile = (ROOT / "deployment/docker/Dockerfile.trainer").read_text(encoding="utf-8")
    chown = next(line for line in dockerfile.splitlines() if "chown -R ml:ml" in line)
    for directory in ["/app/data", "/app/models", "/app/reports", "/app/docs"]:
        assert directory in chown
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    assert compose["services"]["trainer"]["user"] == "${UID:-1000}:${GID:-1000}"
    for name in ["backend", "trainer", "mlflow"]:
        text = (ROOT / f"deployment/docker/Dockerfile.{name}").read_text(encoding="utf-8")
        assert text.count("setuptools==84.2.1") == 2
        assert text.count("wheel==0.46.3") == 2


def test_deploy_jobs_install_smoke_dependencies():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8"))
    for job_name in ["deploy-staging", "deploy-production"]:
        steps = workflow["jobs"][job_name]["steps"]
        assert any(step.get("uses") == "actions/setup-python@v5" for step in steps)
        assert any(
            "pip install" in step.get("run", "") and "httpx" in step["run"] for step in steps
        )


def test_container_smoke_covers_trainer_and_airflow():
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8"))
    build = workflow["jobs"]["build"]
    assert "airflow" in build["strategy"]["matrix"]["component"]
    step_names = {step.get("name") for step in build["steps"]}
    assert "Run complete trainer image pipeline" in step_names
    assert "Verify Airflow dependencies and import DAGs" in step_names
    text = (ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8")
    assert "-e API_KEY=ci-smoke-key" in text
    assert "--add-host credit-scoring-api:127.0.0.1" in text
    assert "scanners: vuln" in text


def test_airflow_image_contains_dvc_and_kubectl():
    dockerfile = (ROOT / "deployment/docker/Dockerfile.airflow").read_text(encoding="utf-8")
    requirements = (ROOT / "requirements/airflow.txt").read_text(encoding="utf-8")
    dag = (ROOT / "airflow/dags/retraining_dag.py").read_text(encoding="utf-8")
    assert "requirements/dvc.txt" in dockerfile
    assert "requirements/airflow.txt" in dockerfile
    assert "/usr/local/bin/kubectl" in dockerfile
    assert "FROM apache/airflow:slim-2.11.1-python3.11" in dockerfile
    assert "apache-airflow==2.11.1" in requirements
    assert "KUBECTL_VERSION=v1.36.8" in dockerfile
    assert "DEBIAN_FRONTEND=noninteractive ACCEPT_EULA=Y apt-get dist-upgrade" in dockerfile
    assert "/usr/local/lib/python3.11/site-packages/setuptools" in dockerfile
    assert "/usr/local/lib/python3.11/site-packages/setuptools-*.dist-info" in dockerfile
    assert "/usr/local/lib/python3.11/site-packages/wheel" in dockerfile
    assert "/usr/local/lib/python3.11/site-packages/wheel-*.dist-info" in dockerfile
    assert "pip uninstall" not in dockerfile
    assert "rm -f /usr/bin/docker" in dockerfile
    assert "setuptools==84.2.1" in dockerfile
    assert "wheel==0.46.3" in dockerfile
    for pin in [
        "Mako==1.3.12",
        "PyJWT==2.15.0",
        "anyio==4.14.2",
        "apache-airflow-providers-ftp==3.15.1",
        "apache-airflow-providers-http==6.0.0",
        "dnspython==2.9.2",
        "fsspec==2026.6.0",
        "s3fs==2026.6.0",
        "python-multipart==0.0.31",
        "sqlparse==0.6.1",
        "urllib3==2.8.0",
        "uv==0.13.4",
    ]:
        assert pin in requirements
    assert "constraints-" not in dockerfile
    assert "pip check" in dockerfile
    assert "command -v dvc" in dag
    task_report = json.loads((ROOT / "reports/airflow_task_test.json").read_text(encoding="utf-8"))
    assert task_report["status"] == "passed"
    assert len(task_report["successful_tasks"]) == 11
    assert task_report["baseline_restore_smoke"] == "passed"


def test_production_secrets_and_runbook_have_safe_contracts():
    for environment in ["staging", "production"]:
        variables = (ROOT / f"infrastructure/environments/{environment}/variables.tf").read_text(
            encoding="utf-8"
        )
        assert "change-me-before-production" not in variables
        assert "default     = null" in variables
        assert "length(var.grafana_admin_password) >= 16" in variables
    frontend = (ROOT / "deployment/docker/Dockerfile.frontend").read_text(encoding="utf-8")
    overlay = (
        ROOT / "deployment/kubernetes/overlays/production/deployment-production.yaml"
    ).read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8")
    assert "USER 101" in frontend
    assert "ENV NGINX_ENVSUBST_FILTER=API_KEY API_KEY=" not in frontend
    assert "readOnlyRootFilesystem: true" in overlay
    assert "aquasecurity/trivy-action@v0.36.0" in workflow
    runbook = (ROOT / "monitoring/RUNBOOK.md").read_text(encoding="utf-8")
    assert "bash scripts/deploy/rollback.sh" in runbook
    assert "./scripts/deploy/rollback.sh" not in runbook
