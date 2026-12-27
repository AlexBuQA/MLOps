#!/usr/bin/env python3
"""Post-deploy smoke test: readiness, metadata, prediction, batch and metrics."""

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from credit_scoring.features import EXAMPLE_APPLICATION  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()
    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    with httpx.Client(
        base_url=args.url.rstrip("/"), headers=headers, timeout=args.timeout
    ) as client:
        ready = client.get("/health/ready")
        ready.raise_for_status()
        assert ready.json()["model_loaded"] is True
        model = client.get("/api/v1/models")
        model.raise_for_status()
        assert model.json()["format"] == "ONNX"
        prediction = client.post("/api/v1/predict", json=EXAMPLE_APPLICATION)
        prediction.raise_for_status()
        body = prediction.json()
        assert 0 <= body["default_probability"] <= 1
        assert body["decision"] in {"approve", "manual_review", "reject"}
        batch = client.post(
            "/api/v1/predict/batch", json={"applications": [EXAMPLE_APPLICATION] * 2}
        )
        batch.raise_for_status()
        assert batch.json()["count"] == 2
        metrics = client.get("/metrics")
        metrics.raise_for_status()
        assert "credit_scoring_predictions_total" in metrics.text
        print(f"SMOKE OK: {args.url}; decision={body['decision']}; model={body['model_version']}")


if __name__ == "__main__":
    main()
