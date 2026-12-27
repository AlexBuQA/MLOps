#!/usr/bin/env python3
"""Обучение NN, оценка, экспорт ONNX и динамическое INT8-квантование."""

import argparse
import copy
import hashlib
import json
import os
import random
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd
import torch
import yaml
from onnxruntime.quantization import QuantType, quantize_dynamic
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from credit_scoring.data import generate_credit_data  # noqa: E402
from credit_scoring.features import FEATURE_NAMES, TARGET  # noqa: E402
from credit_scoring.metrics import classification_metrics  # noqa: E402
from credit_scoring.model.neural_network import (  # noqa: E402
    CreditScoringNN,
    NormalizedCreditNN,
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def preserve_entry(entry: dict) -> dict:
    """Сохраняет release без перезаписи уже опубликованных артефактов."""
    release_dir = ROOT / "models/releases" / re.sub(r"[^A-Za-z0-9_.-]", "-", entry["version"])
    release_dir.mkdir(parents=True, exist_ok=True)
    preserved = dict(entry)
    for key in ["path", "metadata_path"]:
        source = ROOT / entry[key]
        destination = release_dir / source.name
        if source.exists() and source.resolve() != destination.resolve():
            preserved[key] = str(destination.relative_to(ROOT))
            if destination.exists():
                if key == "path" and sha256(source) != sha256(destination):
                    raise ValueError(
                        f"Release {entry['version']} уже существует и неизменяем. "
                        "Задайте новый MODEL_VERSION."
                    )
                # Метаданные существующего release также остаются неизменными.
                continue
            shutil.copy2(source, destination)
        else:
            preserved[key] = str(destination.relative_to(ROOT))
    return preserved


def sigmoid(logits: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(logits, -40, 40)))


def onnx_predict(path: Path, features: np.ndarray, device: str = "cpu") -> np.ndarray:
    providers = ["CPUExecutionProvider"]
    if device == "cuda" and "CUDAExecutionProvider" in ort.get_available_providers():
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path), sess_options=options, providers=providers)
    return sigmoid(session.run(None, {"float_input": features.astype(np.float32)})[0])


def train_model(device: str) -> dict:
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    train_params = params["train"]
    version = os.getenv("MODEL_VERSION", "1.1.0")
    registry_path = ROOT / "models/registry.json"
    existing_registry = (
        json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.exists() else {}
    )
    for variant in ["active", "candidate"]:
        if isinstance(existing_registry.get(variant), dict):
            existing_registry[variant] = preserve_entry(existing_registry[variant])
    if existing_registry:
        write_json(registry_path, existing_registry)
    seed = int(params["seed"])
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(max(1, int(os.getenv("TRAINING_THREADS", "2"))))

    data = pd.read_csv(ROOT / "data/raw/credit_applications.csv")
    train_val, test = train_test_split(
        data,
        test_size=float(train_params["test_size"]),
        random_state=seed,
        stratify=data[TARGET],
    )
    train, validation = train_test_split(
        train_val,
        test_size=float(train_params["validation_size"]),
        random_state=seed,
        stratify=train_val[TARGET],
    )
    scaler = StandardScaler()
    x_train = scaler.fit_transform(train[FEATURE_NAMES]).astype(np.float32)
    x_val = scaler.transform(validation[FEATURE_NAMES]).astype(np.float32)
    y_train = train[TARGET].to_numpy(np.float32)
    y_val = validation[TARGET].to_numpy(np.float32)

    model = CreditScoringNN(
        len(FEATURE_NAMES), list(train_params["hidden_layers"]), float(train_params["dropout"])
    ).to(device)
    positives = max(float(y_train.sum()), 1.0)
    pos_weight = torch.tensor([(len(y_train) - positives) / positives], device=device)
    criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    optimizer = torch.optim.AdamW(model.parameters(), lr=float(train_params["learning_rate"]))
    loader = DataLoader(
        TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train)),
        batch_size=int(train_params["batch_size"]),
        shuffle=True,
        generator=torch.Generator().manual_seed(seed),
    )
    best_loss = float("inf")
    best_state = copy.deepcopy(model.state_dict())
    stale_epochs = 0
    history = []
    for epoch in range(int(train_params["epochs"])):
        model.train()
        train_loss = 0.0
        for features, target in loader:
            features, target = features.to(device), target.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(model(features), target)
            loss.backward()
            optimizer.step()
            train_loss += float(loss.detach()) * len(features)
        model.eval()
        with torch.no_grad():
            val_logits = model(torch.from_numpy(x_val).to(device)).cpu().numpy()
            val_probability = 1 / (1 + np.exp(-val_logits))
            val_loss = float(
                criterion(
                    model(torch.from_numpy(x_val).to(device)), torch.from_numpy(y_val).to(device)
                )
            )
        train_loss /= len(train)
        val_auc = float(roc_auc_score(y_val, val_probability))
        history.append(
            {
                "epoch": epoch + 1,
                "train_loss": train_loss,
                "val_loss": val_loss,
                "val_roc_auc": val_auc,
            }
        )
        if val_loss < best_loss - 1e-5:
            best_loss = val_loss
            best_state = copy.deepcopy(model.state_dict())
            stale_epochs = 0
        else:
            stale_epochs += 1
        if stale_epochs >= int(train_params["patience"]):
            break

    model.load_state_dict(best_state)
    model.eval()
    model_dir = ROOT / "models/trained"
    model_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "state_dict": {key: value.cpu() for key, value in model.state_dict().items()},
        "feature_names": FEATURE_NAMES,
        "hidden_layers": list(train_params["hidden_layers"]),
        "dropout": float(train_params["dropout"]),
        "scaler_mean": torch.tensor(scaler.mean_, dtype=torch.float32),
        "scaler_scale": torch.tensor(scaler.scale_, dtype=torch.float32),
        "threshold": float(params["serve"]["decision_threshold"]),
        "version": version,
    }
    checkpoint_path = model_dir / "model.pt"
    torch.save(checkpoint, checkpoint_path)

    normalized = NormalizedCreditNN(
        model.cpu(), checkpoint["scaler_mean"], checkpoint["scaler_scale"]
    ).eval()
    onnx_path = model_dir / "model.onnx"
    quant_path = model_dir / "model.quant.onnx"
    torch.onnx.export(
        normalized,
        torch.zeros(1, len(FEATURE_NAMES), dtype=torch.float32),
        str(onnx_path),
        input_names=["float_input"],
        output_names=["logits"],
        dynamic_axes={"float_input": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        do_constant_folding=True,
        dynamo=False,
    )
    quantize_dynamic(
        str(onnx_path),
        str(quant_path),
        weight_type=QuantType.QInt8,
        op_types_to_quantize=["MatMul", "Gemm"],
    )

    raw_test = test[FEATURE_NAMES].to_numpy(np.float32)
    with torch.no_grad():
        torch_probability = torch.sigmoid(normalized(torch.from_numpy(raw_test))).numpy()
    onnx_probability = onnx_predict(onnx_path, raw_test)
    quant_probability = onnx_predict(quant_path, raw_test)
    metrics = {
        "pytorch": classification_metrics(test[TARGET].to_numpy(), torch_probability),
        "onnx": classification_metrics(test[TARGET].to_numpy(), onnx_probability),
        "onnx_int8": classification_metrics(test[TARGET].to_numpy(), quant_probability),
    }

    processed = ROOT / "data/processed"
    processed.mkdir(parents=True, exist_ok=True)
    training_frame = pd.concat([train, validation]).sort_index()
    # Reference для drift — независимый holdout, а не данные обучения.
    reference = test.copy()
    reference.to_csv(processed / "reference.csv", index=False)
    test.to_csv(processed / "test.csv", index=False)
    current = generate_credit_data(params["data"]["current_samples"], seed + 100, drift=True)
    current.to_csv(processed / "current.csv", index=False)

    created_at = datetime.now(UTC).isoformat()
    metadata = {
        "name": "credit-default-neural-network",
        "version": version,
        "candidate_version": f"{version}-int8",
        "created_at": created_at,
        "framework": "PyTorch",
        "format": "ONNX",
        "architecture": {
            "input_features": len(FEATURE_NAMES),
            "hidden_layers": list(train_params["hidden_layers"]),
            "dropout": float(train_params["dropout"]),
            "output": "default logit; sigmoid applied in serving",
        },
        "feature_names": FEATURE_NAMES,
        "input_name": "float_input",
        "threshold": float(params["serve"]["decision_threshold"]),
        "decision_policy": {
            "approve": "probability < 0.30",
            "manual_review": "0.30 <= probability < 0.60",
            "reject": "probability >= 0.60",
        },
        "training_rows": len(training_frame),
        "test_rows": len(test),
        "best_epoch": history[min(range(len(history)), key=lambda i: history[i]["val_loss"])][
            "epoch"
        ],
        "metrics": metrics,
        "artifacts": {},
        "data": {
            "kind": "synthetic",
            "raw_sha256": sha256(ROOT / "data/raw/credit_applications.csv"),
            "test_target_rate": float(test[TARGET].mean()),
        },
    }
    for name, path in {
        "pytorch": checkpoint_path,
        "onnx": onnx_path,
        "onnx_int8": quant_path,
    }.items():
        metadata["artifacts"][name] = {
            "path": str(path.relative_to(ROOT)),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
    write_json(ROOT / "models/metadata.json", metadata)
    new_active = preserve_entry(
        {
            "version": version,
            "path": "models/trained/model.onnx",
            "metadata_path": "models/metadata.json",
            "artifact": "onnx",
        }
    )
    new_candidate = preserve_entry(
        {
            "version": f"{version}-int8",
            "path": "models/trained/model.quant.onnx",
            "metadata_path": "models/metadata.json",
            "artifact": "onnx_int8",
        }
    )
    active = existing_registry.get("active", new_active)
    registry = {
        "active": active,
        "candidate": new_candidate,
        "previous_active": existing_registry.get("previous_active"),
        "canary_percent": existing_registry.get(
            "canary_percent", params["serve"]["canary_percent"]
        ),
        "status": "candidate_ready" if active["version"] != new_candidate["version"] else "serving",
        "updated_at": created_at,
    }
    write_json(registry_path, registry)
    report = {
        "created_at": created_at,
        "device": device,
        "history": history,
        "metrics": metrics,
        "onnx_max_absolute_logit_difference": float(
            np.max(
                np.abs(
                    np.log(torch_probability / (1 - torch_probability))
                    - np.log(onnx_probability / (1 - onnx_probability))
                )
            )
        ),
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/training_metrics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if os.getenv("ENABLE_MLFLOW", "false").lower() == "true":
        try:
            import mlflow

            mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", f"file:{ROOT / 'mlruns'}"))
            mlflow.set_experiment("credit-scoring")
            with mlflow.start_run(run_name="nn-onnx-int8"):
                mlflow.log_params(train_params)
                mlflow.log_metrics(
                    {
                        f"onnx_{key}": value
                        for key, value in metrics["onnx"].items()
                        if isinstance(value, (int, float))
                    }
                )
                mlflow.log_artifacts(str(model_dir), artifact_path="model")
                mlflow.log_artifact(str(ROOT / "models/metadata.json"))
                run = mlflow.active_run()
                write_json(
                    ROOT / "models/promotion/mlflow_run.json",
                    {
                        "run_id": run.info.run_id,
                        "artifact_uri": run.info.artifact_uri,
                        "model_version": version,
                    },
                )
        except ImportError:
            print("MLflow не установлен: локальные артефакты сохранены без tracking-run.")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = parser.parse_args()
    if args.device == "cuda" and not torch.cuda.is_available():
        raise SystemExit("CUDA недоступна. Запустите без --device cuda.")
    report = train_model(args.device)
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    print("Артефакты сохранены в models/trained и models/metadata.json")


if __name__ == "__main__":
    main()
