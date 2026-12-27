"""Airflow: переобучение по расписанию и триггер по новым данным + дрифту."""

import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator, ShortCircuitOperator
from airflow.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.utils.trigger_rule import TriggerRule

PROJECT = Path(os.getenv("CREDIT_SCORING_PROJECT", "/opt/airflow/project"))
PYTHON = os.getenv("PYTHON_EXECUTABLE", "python")
STATE_FILE = PROJECT / "reports/airflow_last_processed.json"
DEFAULT_ARGS = {
    "owner": "mlops",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
}


def check_data_contract() -> None:
    import pandas as pd

    features = json.loads((PROJECT / "models/metadata.json").read_text())["feature_names"]
    data = pd.read_csv(PROJECT / "data/raw/credit_applications.csv")
    missing = set(features + ["default"]) - set(data.columns)
    assert not missing, f"Missing columns: {missing}"
    assert len(data) >= 1000, "Insufficient training rows"
    assert not data[features + ["default"]].isna().any().any(), "Null values found"
    assert set(data["default"].unique()) <= {0, 1}, "Target must be binary"


def snapshot_active() -> None:
    target = PROJECT / "models/promotion"
    target.mkdir(parents=True, exist_ok=True)
    for source in ["models/metadata.json", "models/registry.json", "reports/training_metrics.json"]:
        shutil.copy2(PROJECT / source, target / f"baseline_{Path(source).name}")
    for name in ["model.pt", "model.onnx", "model.quant.onnx"]:
        shutil.copy2(PROJECT / "models/trained" / name, target / f"baseline_{name}")


def quality_gate() -> None:
    current = json.loads((PROJECT / "models/metadata.json").read_text())
    baseline_path = PROJECT / "models/promotion/baseline_metadata.json"
    baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else current
    new_auc = current["metrics"]["onnx"]["roc_auc"]
    old_auc = baseline["metrics"]["onnx"]["roc_auc"]
    if new_auc < 0.65 or new_auc < old_auc - 0.005:
        raise ValueError(f"Quality gate failed: new ROC AUC={new_auc:.4f}, baseline={old_auc:.4f}")
    approval = {
        "approved_at": datetime.utcnow().isoformat() + "Z",
        "version": current["version"],
        "roc_auc": new_auc,
        "baseline_roc_auc": old_auc,
        "status": "approved_for_canary",
    }
    (PROJECT / "models/promotion/approved.json").write_text(json.dumps(approval, indent=2))


def restore_baseline() -> None:
    target = PROJECT / "models/promotion"
    for name in ["model.pt", "model.onnx", "model.quant.onnx"]:
        backup = target / f"baseline_{name}"
        if backup.exists():
            shutil.copy2(backup, PROJECT / "models/trained" / name)
    if (target / "baseline_metadata.json").exists():
        shutil.copy2(target / "baseline_metadata.json", PROJECT / "models/metadata.json")
    if (target / "baseline_registry.json").exists():
        shutil.copy2(target / "baseline_registry.json", PROJECT / "models/registry.json")
    if (target / "baseline_training_metrics.json").exists():
        shutil.copy2(
            target / "baseline_training_metrics.json", PROJECT / "reports/training_metrics.json"
        )


def register_candidate() -> None:
    target = PROJECT / "models/promotion"
    if os.getenv("ENABLE_MLFLOW", "false").lower() != "true":
        (target / "registered.json").write_text(
            json.dumps({"status": "skipped_local_file_registry"})
        )
        return
    import mlflow

    run_info = json.loads((target / "mlflow_run.json").read_text())
    metadata = json.loads((PROJECT / "models/metadata.json").read_text())
    result = mlflow.register_model(
        model_uri=f"{run_info['artifact_uri']}/model", name="credit-default-neural-network"
    )
    client = mlflow.tracking.MlflowClient()
    client.set_model_version_tag(
        "credit-default-neural-network", result.version, "stage", "candidate"
    )
    client.set_model_version_tag(
        "credit-default-neural-network", result.version, "onnx_version", metadata["version"]
    )
    (target / "registered.json").write_text(
        json.dumps({"status": "registered", "version": result.version, "stage": "candidate"})
    )


def new_data_available() -> bool:
    current = PROJECT / "data/processed/current.csv"
    if not current.exists():
        return False
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    return current.stat().st_mtime > state.get("processed_mtime", 0)


def drift_detected() -> bool:
    report = PROJECT / "reports/drift_summary.json"
    if not report.exists():
        return False
    return bool(json.loads(report.read_text()).get("retraining_recommended"))


def mark_processed() -> None:
    current = PROJECT / "data/processed/current.csv"
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"processed_mtime": current.stat().st_mtime}))


with DAG(
    dag_id="credit_scoring_retraining",
    description="Weekly retraining, ONNX validation, quality gate and canary approval",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 1, 1),
    schedule="0 3 * * 1",
    catchup=False,
    max_active_runs=1,
    tags=["mlops", "retraining"],
) as retraining_dag:
    snapshot = PythonOperator(task_id="snapshot_active_model", python_callable=snapshot_active)
    quality = PythonOperator(task_id="check_data_contract", python_callable=check_data_contract)
    generate = BashOperator(
        task_id="prepare_data",
        bash_command=f"cd {PROJECT} && {PYTHON} scripts/model_training/generate_data.py",
    )
    train = BashOperator(
        task_id="train_and_convert",
        bash_command=(
            f"cd {PROJECT} && "
            f'export MODEL_VERSION="${{MODEL_VERSION:-$(date +%Y.%m.%d-%H%M%S)}}" && '
            f"{PYTHON} scripts/model_training/train.py"
        ),
        execution_timeout=timedelta(minutes=45),
    )
    validate = BashOperator(
        task_id="validate_onnx",
        bash_command=f"cd {PROJECT} && {PYTHON} scripts/model_training/validate_onnx.py",
    )
    gate = PythonOperator(task_id="automatic_quality_gate", python_callable=quality_gate)
    register = PythonOperator(task_id="register_candidate", python_callable=register_candidate)
    publish = BashOperator(
        task_id="deploy_and_smoke_candidate",
        bash_command=(
            f"cd {PROJECT} && "
            'if [ -n "${KUBERNETES_NAMESPACE:-}" ] && [ -n "${CANDIDATE_IMAGE:-}" ]; then '
            f'{PYTHON} scripts/deploy/promote_candidate.py --kubernetes-namespace "$KUBERNETES_NAMESPACE" '
            '--candidate-image "$CANDIDATE_IMAGE" --url "${BACKEND_URL:-http://localhost:8000}" '
            '--api-key "$API_KEY"; else '
            f'{PYTHON} scripts/deploy/promote_candidate.py --url "${{BACKEND_URL:-http://backend:8000}}" '
            '--api-key "$API_KEY"; fi'
        ),
        execution_timeout=timedelta(minutes=15),
    )
    dvc_push = BashOperator(
        task_id="push_versioned_artifacts",
        bash_command=(
            f"cd {PROJECT} && command -v dvc >/dev/null || {{ echo 'DVC is required' >&2; exit 1; }}; "
            "if dvc remote list | grep -q .; then dvc push; "
            "else echo 'DVC remote is not configured; immutable local release is retained'; fi"
        ),
    )
    promote = BashOperator(
        task_id="optional_promote_active",
        bash_command=(
            f'cd {PROJECT} && if [ "${{AUTO_PROMOTE_ACTIVE:-false}}" = "true" ]; then '
            f"{PYTHON} scripts/deploy/promote_active.py --confirm-active "
            '--url "${BACKEND_URL:-http://backend:8000}" --api-key "$API_KEY"; '
            "else echo 'Candidate deployed; active promotion requires explicit approval'; fi"
        ),
    )
    restore = PythonOperator(
        task_id="restore_previous_model",
        python_callable=restore_baseline,
        trigger_rule=TriggerRule.ONE_FAILED,
    )
    snapshot >> quality >> generate >> train >> validate >> gate
    gate >> register >> publish >> dvc_push >> promote
    [generate, train, validate, gate, register, publish, dvc_push, promote] >> restore

with DAG(
    dag_id="credit_scoring_drift_monitor",
    description="Hourly new-data check, Evidently drift and conditional retraining trigger",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 1, 1),
    schedule="@hourly",
    catchup=False,
    max_active_runs=1,
    tags=["mlops", "drift"],
) as drift_dag:
    new_data = ShortCircuitOperator(
        task_id="new_data_available", python_callable=new_data_available
    )
    drift = BashOperator(
        task_id="compute_evidently_drift",
        bash_command=f"cd {PROJECT} && {PYTHON} scripts/monitoring/drift_monitoring.py",
    )
    should_retrain = ShortCircuitOperator(task_id="drift_detected", python_callable=drift_detected)
    trigger = TriggerDagRunOperator(
        task_id="trigger_retraining",
        trigger_dag_id="credit_scoring_retraining",
        wait_for_completion=False,
        reset_dag_run=True,
    )
    mark = PythonOperator(task_id="mark_current_data_processed", python_callable=mark_processed)
    new_data >> drift >> should_retrain >> trigger >> mark
