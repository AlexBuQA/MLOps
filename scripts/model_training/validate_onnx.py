#!/usr/bin/env python3
"""Численная валидация исходной, ONNX и quantized ONNX моделей."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from credit_scoring.features import FEATURE_NAMES, TARGET  # noqa: E402
from credit_scoring.metrics import classification_metrics  # noqa: E402
from credit_scoring.model.neural_network import build_from_checkpoint, load_checkpoint  # noqa: E402


def main() -> None:
    checkpoint = load_checkpoint(ROOT / "models/trained/model.pt")
    model, _, _ = build_from_checkpoint(checkpoint, normalized=True)
    test = pd.read_csv(ROOT / "data/processed/test.csv").head(512)
    features = test[FEATURE_NAMES].to_numpy(np.float32)
    target = test[TARGET].to_numpy()
    with torch.no_grad():
        reference_logits = model(torch.from_numpy(features)).numpy()
    results = {}
    for name, filename in [("onnx", "model.onnx"), ("onnx_int8", "model.quant.onnx")]:
        path = ROOT / "models/trained" / filename
        onnx.checker.check_model(onnx.load(str(path)))
        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        logits = session.run(None, {"float_input": features})[0]
        probability = 1 / (1 + np.exp(-logits))
        results[name] = {
            "max_absolute_logit_difference": float(np.max(np.abs(reference_logits - logits))),
            "mean_absolute_logit_difference": float(np.mean(np.abs(reference_logits - logits))),
            "probability_min": float(probability.min()),
            "probability_max": float(probability.max()),
            "metrics": classification_metrics(target, probability),
            "size_bytes": path.stat().st_size,
            "input_shape": session.get_inputs()[0].shape,
        }
    assert results["onnx"]["max_absolute_logit_difference"] < 1e-4, results["onnx"]
    assert results["onnx_int8"]["max_absolute_logit_difference"] < 0.15, results["onnx_int8"]
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "status": "passed",
        "checked_samples": len(test),
        "tolerances": {"onnx_logits": 1e-4, "int8_logits": 0.15},
        "results": results,
    }
    output = ROOT / "reports/onnx_validation.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
