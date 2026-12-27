"""Prometheus-метрики приложения и качества модели."""

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS = Counter(
    "credit_scoring_http_requests_total", "HTTP requests", ["method", "path", "status"]
)
HTTP_LATENCY = Histogram(
    "credit_scoring_http_request_duration_seconds",
    "HTTP request latency",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)
PREDICTIONS = Counter(
    "credit_scoring_predictions_total", "Predictions", ["variant", "model_version", "decision"]
)
PREDICTION_PROBABILITY = Histogram(
    "credit_scoring_default_probability",
    "Predicted default probability",
    ["variant"],
    buckets=(0.01, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99),
)
INFERENCE_LATENCY = Histogram(
    "credit_scoring_inference_duration_seconds",
    "ONNX inference latency",
    ["variant"],
    buckets=(0.0001, 0.00025, 0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.1),
)
CACHE_EVENTS = Counter("credit_scoring_cache_events_total", "Cache events", ["result"])
DRIFT_SHARE = Gauge("credit_scoring_drifted_features_share", "Share of drifted features")
DRIFT_DETECTED = Gauge("credit_scoring_drift_detected", "Dataset drift flag")
MODEL_ROC_AUC = Gauge("credit_scoring_model_roc_auc", "Offline ROC AUC", ["variant"])
MODEL_PERFORMANCE_DECAY = Gauge(
    "credit_scoring_model_performance_decay", "Reference ROC AUC minus current ROC AUC"
)
MODEL_INFO = Gauge("credit_scoring_model_info", "Loaded model information", ["version", "format"])
