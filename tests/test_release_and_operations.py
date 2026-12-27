import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from credit_scoring.api.app import settings
from credit_scoring.api.model_runtime import ModelRuntime
from credit_scoring.settings import Settings, get_settings

ROOT = Path(__file__).resolve().parents[1]


def test_stable_ab_assignment_does_not_depend_on_request_id():
    runtime = ModelRuntime(get_settings())
    features = np.array(
        [[35, 95000, 8, 650000, 36, 0.32, 3, 0, 10, 180000, 1, 1]],
        dtype=np.float32,
    )
    first = runtime.predict(features, "request-A")
    second = runtime.predict(features, "request-B")
    assert first.variant == second.variant
    assert first.probability == second.probability
    forced_candidate = ModelRuntime(Settings(canary_percent=100, redis_enabled=False))
    assert forced_candidate.predict(features).variant == "candidate"


def test_registry_has_independent_versioned_artifacts():
    registry = json.loads((ROOT / "models/registry.json").read_text())
    assert registry["active"]["path"] != registry["candidate"]["path"]
    for variant in ["active", "candidate"]:
        entry = registry[variant]
        assert entry["path"].startswith("models/releases/")
        assert (ROOT / entry["path"]).exists()
        assert (ROOT / entry["metadata_path"]).exists()


def test_existing_release_cannot_be_overwritten(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "train_release_test", ROOT / "scripts/model_training/train.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    source = tmp_path / "models/trained/model.onnx"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"release-v1")
    entry = {
        "version": "2.0.0",
        "path": "models/trained/model.onnx",
        "metadata_path": "models/metadata.json",
        "artifact": "onnx",
    }
    module.preserve_entry(entry)
    source.write_bytes(b"release-v2")
    with pytest.raises(ValueError, match="неизменяем"):
        module.preserve_entry(entry)


def test_reload_endpoint_requires_key_when_enabled(client):
    previous = settings.api_key
    settings.api_key = "pytest-secret"
    try:
        assert client.post("/api/v1/models/reload").status_code == 401
        response = client.post("/api/v1/models/reload", headers={"X-API-Key": "pytest-secret"})
        assert response.status_code == 200
        assert response.json()["status"] == "reloaded"
    finally:
        settings.api_key = previous


def test_drift_uses_holdout_and_separate_dimensions():
    reference = pd.read_csv(ROOT / "data/processed/reference.csv")
    test = pd.read_csv(ROOT / "data/processed/test.csv")
    pd.testing.assert_frame_equal(reference, test)
    report = json.loads((ROOT / "reports/drift_summary.json").read_text())
    assert report["reference_dataset_role"] == "independent_holdout"
    assert report["drifted_features"] <= 12
    assert report["concept_drift_detected"] is True
    assert "target_drift_detected" in report
    assert "prediction_drift_detected" in report


def test_promote_and_rollback_registry_lifecycle(tmp_path):
    shutil.copytree(ROOT / "models", tmp_path / "models")
    (tmp_path / "reports").mkdir()
    approval = json.loads((ROOT / "models/promotion/approved.json").read_text())
    (tmp_path / "models/promotion/approved.json").write_text(json.dumps(approval))
    original = json.loads((tmp_path / "models/registry.json").read_text())
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/deploy/promote_candidate.py"),
            "--root",
            str(tmp_path),
            "--no-deploy",
        ],
        check=True,
        cwd=ROOT,
    )
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/deploy/promote_active.py"),
            "--root",
            str(tmp_path),
            "--confirm-active",
            "--no-deploy",
        ],
        check=True,
        cwd=ROOT,
    )
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/deploy/rollback_model.py"),
            "--root",
            str(tmp_path),
            "--no-deploy",
        ],
        check=True,
        cwd=ROOT,
    )
    restored = json.loads((tmp_path / "models/registry.json").read_text())
    assert restored["active"] == original["active"]
    assert restored["canary_percent"] == 0
    runtime = ModelRuntime(
        Settings(registry_path=tmp_path / "models/registry.json", redis_enabled=False)
    )
    features = np.array(
        [[35, 95000, 8, 650000, 36, 0.32, 3, 0, 10, 180000, 1, 1]],
        dtype=np.float32,
    )
    assert runtime.canary_percent == 0
    assert runtime.predict(features).variant == "active"


def test_security_and_operations_configuration():
    network = (ROOT / "infrastructure/modules/network/main.tf").read_text()
    kubernetes = (ROOT / "infrastructure/modules/kubernetes/main.tf").read_text()
    assert "loadbalancer_healthchecks" in network
    assert "api_allowed_cidrs" in network
    assert "kms.keys.encrypterDecrypter" in kubernetes
    redis = (ROOT / "deployment/kubernetes/base/redis.yaml").read_text()
    candidate = (ROOT / "deployment/kubernetes/optional/istio/candidate.yaml").read_text()
    assert "runAsNonRoot: true" in redis
    assert "seccompProfile: {type: RuntimeDefault}" in redis
    assert "seccompProfile: {type: RuntimeDefault}" in candidate
    workflow = (ROOT / ".github/workflows/ci-cd.yml").read_text()
    assert "bash scripts/deploy/rollback.sh" in workflow
    assert "--api-key" in workflow
    assert "./scripts/deploy/rollback.sh" not in workflow


def test_loki_and_nginx_contracts():
    rules = yaml.safe_load((ROOT / "monitoring/loki/rules/credit-scoring.yml").read_text())
    assert rules["groups"][0]["rules"][0]["labels"]["source"] == "loki"
    nginx = (ROOT / "frontend/nginx.conf").read_text()
    dockerfile = (ROOT / "deployment/docker/Dockerfile.frontend").read_text()
    assert 'proxy_set_header X-API-Key "${API_KEY}"' in nginx
    assert "NGINX_ENVSUBST_FILTER=API_KEY" in dockerfile
    assert "/etc/nginx/templates/default.conf.template" in dockerfile
    assert "nginx-unprivileged:1.31.7-alpine3.24" in dockerfile
    assert "USER root\nRUN apk upgrade --no-cache" in dockerfile
    deployment = (ROOT / "deployment/kubernetes/base/frontend.yaml").read_text(encoding="utf-8")
    assert "name: nginx-conf, mountPath: /etc/nginx/conf.d" in deployment
    assert "name: nginx-conf, emptyDir: {}" in deployment
