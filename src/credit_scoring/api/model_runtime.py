"""Versioned ONNX Runtime: stable A/B, verified reload и independent active/candidate."""

import hashlib
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from credit_scoring.api.cache import PredictionCache
from credit_scoring.api.metrics import CACHE_EVENTS, INFERENCE_LATENCY, MODEL_INFO, MODEL_ROC_AUC
from credit_scoring.settings import Settings


@dataclass
class RuntimePrediction:
    probability: float
    model_version: str
    variant: str
    inference_ms: float
    cached: bool


class ModelRuntime:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.RLock()
        self.cache = PredictionCache(
            settings.redis_enabled, settings.redis_url, settings.cache_ttl_seconds
        )
        self._load_and_verify()

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _verify_artifact(self, path: Path, metadata: dict, kind: str) -> None:
        expected = metadata["artifacts"][kind]
        if path.stat().st_size != expected["bytes"] or self._sha256(path) != expected["sha256"]:
            raise ValueError(f"Artifact integrity check failed: {path}")

    def _entries(self) -> tuple[dict, dict, int]:
        registry_path = self.settings.resolve_path(self.settings.registry_path)
        if registry_path.exists():
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
            canary_percent = int(registry.get("canary_percent", self.settings.canary_percent))
            return registry["active"], registry["candidate"], canary_percent
        return (
            {
                "version": "",
                "path": str(self.settings.model_path),
                "metadata_path": str(self.settings.metadata_path),
                "artifact": "onnx",
            },
            {
                "version": "",
                "path": str(self.settings.candidate_model_path),
                "metadata_path": str(self.settings.metadata_path),
                "artifact": "onnx_int8",
            },
            self.settings.canary_percent,
        )

    def _load_and_verify(self) -> None:
        active_entry, candidate_entry, registry_canary_percent = self._entries()
        active_metadata_path = self.settings.resolve_path(Path(active_entry["metadata_path"]))
        candidate_metadata_path = self.settings.resolve_path(Path(candidate_entry["metadata_path"]))
        active_metadata = json.loads(active_metadata_path.read_text(encoding="utf-8"))
        candidate_metadata = json.loads(candidate_metadata_path.read_text(encoding="utf-8"))
        active_path = self.settings.resolve_path(Path(active_entry["path"]))
        candidate_path = self.settings.resolve_path(Path(candidate_entry["path"]))
        self._verify_artifact(active_path, active_metadata, active_entry.get("artifact", "onnx"))
        self._verify_artifact(
            candidate_path, candidate_metadata, candidate_entry.get("artifact", "onnx_int8")
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = self.settings.ort_intra_threads
        options.inter_op_num_threads = self.settings.ort_inter_threads
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sessions = {
            "active": ort.InferenceSession(
                str(active_path), options, providers=["CPUExecutionProvider"]
            ),
            "candidate": ort.InferenceSession(
                str(candidate_path), options, providers=["CPUExecutionProvider"]
            ),
        }
        versions = {
            "active": active_entry["version"] or active_metadata["version"],
            "candidate": candidate_entry["version"] or candidate_metadata["candidate_version"],
        }
        # Явный CANARY_PERCENT в env — override; иначе registry управляет lifecycle.
        canary_percent = (
            self.settings.canary_percent
            if "canary_percent" in self.settings.model_fields_set
            else registry_canary_percent
        )
        with self._lock:
            self.sessions = sessions
            self.versions = versions
            self.canary_percent = canary_percent
            self.metadata = dict(active_metadata)
            self.metadata["candidate_version"] = versions["candidate"]
            self.candidate_metadata = candidate_metadata
        MODEL_INFO.clear()
        MODEL_INFO.labels(version=versions["active"], format="ONNX").set(1)
        MODEL_ROC_AUC.labels(variant="active").set(active_metadata["metrics"]["onnx"]["roc_auc"])
        candidate_kind = candidate_entry.get("artifact", "onnx_int8")
        MODEL_ROC_AUC.labels(variant="candidate").set(
            candidate_metadata["metrics"][candidate_kind]["roc_auc"]
        )

    def reload(self) -> dict:
        """Атомарно меняет sessions после проверки registry, ONNX и SHA-256."""
        self._load_and_verify()
        return dict(self.versions)

    def choose_variant(self, assignment_key: str) -> str:
        bucket = int(hashlib.sha256(assignment_key.encode()).hexdigest()[:8], 16) % 100
        with self._lock:
            canary_percent = self.canary_percent
        return "candidate" if bucket < canary_percent else "active"

    @staticmethod
    def assignment_key(features: np.ndarray) -> str:
        """Одинаковая заявка всегда получает один variant, независимо от request ID."""
        return hashlib.sha256(np.asarray(features, dtype=np.float32).tobytes()).hexdigest()

    @staticmethod
    def _sigmoid(logit: np.ndarray) -> np.ndarray:
        return 1 / (1 + np.exp(-np.clip(logit, -40, 40)))

    def predict(self, features: np.ndarray, request_id: str = "") -> RuntimePrediction:
        variant = self.choose_variant(self.assignment_key(features))
        with self._lock:
            session = self.sessions[variant]
            version = self.versions[variant]
        cache_key = self.cache.key(version, features)
        cached_value = self.cache.get(cache_key)
        if cached_value is not None:
            CACHE_EVENTS.labels(result="hit").inc()
            return RuntimePrediction(cached_value, version, variant, 0.0, True)
        CACHE_EVENTS.labels(result="miss").inc()
        started = time.perf_counter()
        logits = session.run(None, {"float_input": features.astype(np.float32)})[0]
        probability = float(self._sigmoid(logits)[0])
        elapsed_ms = (time.perf_counter() - started) * 1000
        INFERENCE_LATENCY.labels(variant=variant).observe(elapsed_ms / 1000)
        self.cache.set(cache_key, probability)
        return RuntimePrediction(probability, version, variant, elapsed_ms, False)

    def predict_many(self, features: np.ndarray, request_id: str = "") -> RuntimePrediction:
        """Batch-инференс без кэша: один ONNX-вызов для всего списка."""
        variant = self.choose_variant(self.assignment_key(features))
        with self._lock:
            session = self.sessions[variant]
            version = self.versions[variant]
        started = time.perf_counter()
        logits = session.run(None, {"float_input": features.astype(np.float32)})[0]
        probabilities = self._sigmoid(logits)
        elapsed_ms = (time.perf_counter() - started) * 1000
        INFERENCE_LATENCY.labels(variant=variant).observe(elapsed_ms / 1000)
        return RuntimePrediction(probabilities, version, variant, elapsed_ms, False)
