from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd

from credit_scoring.api.app import decision_for
from credit_scoring.api.model_runtime import ModelRuntime
from credit_scoring.data import generate_credit_data
from credit_scoring.features import FEATURE_NAMES
from credit_scoring.settings import get_settings

ROOT = Path(__file__).resolve().parents[1]


def test_onnx_models_have_dynamic_batch_and_valid_output():
    frame = pd.read_csv(ROOT / "data/processed/test.csv").head(5)
    features = frame[FEATURE_NAMES].to_numpy(np.float32)
    for filename in ["model.onnx", "model.quant.onnx"]:
        session = ort.InferenceSession(
            str(ROOT / "models/trained" / filename), providers=["CPUExecutionProvider"]
        )
        assert session.get_inputs()[0].shape[1] == len(FEATURE_NAMES)
        logits = session.run(None, {"float_input": features})[0]
        assert logits.shape == (5,)
        probability = 1 / (1 + np.exp(-logits))
        assert np.all((probability >= 0) & (probability <= 1))


def test_runtime_is_deterministic_without_redis():
    runtime = ModelRuntime(get_settings())
    features = np.array(
        [[35, 95000, 8, 650000, 36, 0.32, 3, 0, 10, 180000, 1, 1]], dtype=np.float32
    )
    first = runtime.predict(features, "stable-request-id")
    second = runtime.predict(features, "stable-request-id")
    assert first.probability == second.probability
    assert first.variant == second.variant


def test_decision_boundaries():
    assert decision_for(0.29) == ("approve", "low")
    assert decision_for(0.30) == ("manual_review", "medium")
    assert decision_for(0.59) == ("manual_review", "medium")
    assert decision_for(0.60) == ("reject", "high")


def test_synthetic_data_reproducible_and_drifted():
    first = generate_credit_data(100, seed=7)
    second = generate_credit_data(100, seed=7)
    drifted = generate_credit_data(100, seed=7, drift=True)
    pd.testing.assert_frame_equal(first, second)
    assert list(first.columns) == FEATURE_NAMES + ["default"]
    assert first["monthly_income"].mean() > drifted["monthly_income"].mean()
    assert first["debt_to_income"].mean() < drifted["debt_to_income"].mean()
