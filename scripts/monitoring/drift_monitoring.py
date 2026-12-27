#!/usr/bin/env python3
"""Раздельные Evidently-отчеты: feature, target/prediction drift и model decay."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
import pandas as pd
import yaml
from evidently import ColumnMapping
from evidently.metric_preset import ClassificationPreset, DataDriftPreset, TargetDriftPreset
from evidently.report import Report
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from credit_scoring.features import FEATURE_NAMES, TARGET  # noqa: E402


def find_value(payload: Any, key: str) -> Any:
    if isinstance(payload, dict):
        if key in payload:
            return payload[key]
        for value in payload.values():
            found = find_value(value, key)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = find_value(value, key)
            if found is not None:
                return found
    return None


def predict(frame: pd.DataFrame, session: ort.InferenceSession) -> np.ndarray:
    features = frame[FEATURE_NAMES].to_numpy(np.float32)
    logits = session.run(None, {"float_input": features})[0]
    return 1 / (1 + np.exp(-np.clip(logits, -40, 40)))


def drift_result(raw: dict) -> tuple[int, float, bool]:
    columns = int(find_value(raw, "number_of_drifted_columns") or 0)
    share = float(find_value(raw, "share_of_drifted_columns") or 0)
    dataset_drift = bool(find_value(raw, "dataset_drift"))
    return columns, share, dataset_drift


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, default=ROOT / "data/processed/reference.csv")
    parser.add_argument("--current", type=Path, default=ROOT / "data/processed/current.csv")
    parser.add_argument("--model", type=Path, default=ROOT / "models/trained/model.onnx")
    args = parser.parse_args()
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    reference = pd.read_csv(args.reference)
    current = pd.read_csv(args.current)
    session = ort.InferenceSession(str(args.model), providers=["CPUExecutionProvider"])
    for frame in (reference, current):
        probability = predict(frame, session)
        frame["default_probability"] = probability
        frame["prediction"] = (probability >= 0.5).astype(int)

    feature_report = Report(metrics=[DataDriftPreset()])
    feature_report.run(reference_data=reference[FEATURE_NAMES], current_data=current[FEATURE_NAMES])
    feature_path = ROOT / "monitoring/reports/drift_report.html"
    feature_path.parent.mkdir(parents=True, exist_ok=True)
    feature_report.save_html(str(feature_path))
    feature_columns, feature_share, feature_dataset_drift = drift_result(feature_report.as_dict())

    mapping = ColumnMapping(target=TARGET, prediction="prediction", pos_label=1)
    performance_report = Report(metrics=[TargetDriftPreset(), ClassificationPreset()])
    performance_report.run(reference_data=reference, current_data=current, column_mapping=mapping)
    performance_report.save_html(str(ROOT / "monitoring/reports/model_performance_report.html"))

    prediction_report = Report(metrics=[DataDriftPreset()])
    prediction_columns = ["prediction", "default_probability"]
    prediction_report.run(
        reference_data=reference[prediction_columns], current_data=current[prediction_columns]
    )
    prediction_count, prediction_share, _ = drift_result(prediction_report.as_dict())

    reference_auc = float(roc_auc_score(reference[TARGET], reference["default_probability"]))
    current_auc = float(roc_auc_score(current[TARGET], current["default_probability"]))
    performance_decay = max(0.0, reference_auc - current_auc)
    reference_target_rate = float(reference[TARGET].mean())
    current_target_rate = float(current[TARGET].mean())
    target_rate_delta = abs(reference_target_rate - current_target_rate)
    thresholds = {
        "drifted_features_share": float(params["drift"]["share_threshold"]),
        "performance_decay": float(params["drift"]["performance_decay_threshold"]),
        "prediction_drift_share": float(params["drift"]["prediction_share_threshold"]),
        "target_rate_delta": float(params["drift"]["target_rate_delta_threshold"]),
    }
    data_drift = feature_share >= thresholds["drifted_features_share"]
    concept_drift = performance_decay >= thresholds["performance_decay"]
    target_drift = target_rate_delta >= thresholds["target_rate_delta"]
    prediction_drift = prediction_share >= thresholds["prediction_drift_share"]
    any_drift = data_drift or concept_drift or target_drift or prediction_drift
    summary = {
        "created_at": datetime.now(UTC).isoformat(),
        "status": "computed",
        "reference_dataset_role": "independent_holdout",
        "reference_rows": len(reference),
        "current_rows": len(current),
        "drifted_features": feature_columns,
        "drifted_features_share": round(feature_share, 6),
        "evidently_dataset_drift": feature_dataset_drift,
        "data_drift_detected": data_drift,
        "reference_roc_auc": round(reference_auc, 6),
        "current_roc_auc": round(current_auc, 6),
        "performance_decay": round(performance_decay, 6),
        "concept_drift_detected": concept_drift,
        "reference_target_rate": round(reference_target_rate, 6),
        "current_target_rate": round(current_target_rate, 6),
        "target_rate_delta": round(target_rate_delta, 6),
        "target_drift_detected": target_drift,
        "drifted_prediction_columns": prediction_count,
        "prediction_drift_share": round(prediction_share, 6),
        "prediction_drift_detected": prediction_drift,
        "drift_detected": bool(any_drift),
        "retraining_recommended": bool(data_drift or concept_drift or target_drift),
        "thresholds": thresholds,
        "report_html": "monitoring/reports/drift_report.html",
        "performance_report_html": "monitoring/reports/model_performance_report.html",
        "note": "Feature, target и prediction drift разделены; decay считается только на independent holdout.",
    }
    (ROOT / "reports/drift_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    prometheus = (
        "# HELP credit_scoring_drifted_features_share Share of drifted input features\n"
        "# TYPE credit_scoring_drifted_features_share gauge\n"
        f"credit_scoring_drifted_features_share {feature_share}\n"
        "# HELP credit_scoring_drift_detected Drift or performance decay flag\n"
        "# TYPE credit_scoring_drift_detected gauge\n"
        f"credit_scoring_drift_detected {int(any_drift)}\n"
        "# HELP credit_scoring_prediction_drift_share Prediction columns drift share\n"
        "# TYPE credit_scoring_prediction_drift_share gauge\n"
        f"credit_scoring_prediction_drift_share {prediction_share}\n"
        "# HELP credit_scoring_offline_roc_auc Offline ROC AUC\n"
        "# TYPE credit_scoring_offline_roc_auc gauge\n"
        f'credit_scoring_offline_roc_auc{{dataset="reference"}} {reference_auc}\n'
        f'credit_scoring_offline_roc_auc{{dataset="current"}} {current_auc}\n'
    )
    (ROOT / "reports/drift_metrics.prom").write_text(prometheus, encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
