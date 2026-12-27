"""FastAPI-сервис кредитного скоринга."""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Request, Security
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.security.api_key import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from credit_scoring import __version__
from credit_scoring.api.metrics import (
    DRIFT_DETECTED,
    DRIFT_SHARE,
    HTTP_LATENCY,
    HTTP_REQUESTS,
    MODEL_PERFORMANCE_DECAY,
    PREDICTION_PROBABILITY,
    PREDICTIONS,
)
from credit_scoring.api.model_runtime import ModelRuntime
from credit_scoring.api.schemas import (
    BatchApplicationRequest,
    BatchPredictionResponse,
    CreditApplication,
    HealthResponse,
    ModelInfoResponse,
    PredictionResponse,
)
from credit_scoring.features import FEATURE_NAMES
from credit_scoring.logging_config import configure_logging
from credit_scoring.settings import get_settings

settings = get_settings()
configure_logging(settings.log_level, settings.resolve_path(settings.log_file))
logger = logging.getLogger(__name__)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runtime = ModelRuntime(settings)
    update_drift_metrics()
    logger.info("Model runtime initialized", extra={"request_id": "startup"})
    yield


app = FastAPI(
    title="Credit Scoring MLOps API",
    description="ONNX-инференс NN, A/B-тестирование, Prometheus-метрики и drift-status.",
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:128]
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - started
    path = request.url.path
    HTTP_REQUESTS.labels(request.method, path, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.method, path).observe(elapsed)
    response.headers["X-Request-ID"] = request_id
    logger.info(
        "HTTP request completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": path,
            "status_code": response.status_code,
            "duration_ms": round(elapsed * 1000, 3),
        },
    )
    return response


async def verify_api_key(key: str | None = Security(api_key_header)) -> None:
    if settings.api_key and key != settings.api_key:
        raise HTTPException(status_code=401, detail="Недействительный или отсутствующий X-API-Key")


def update_drift_metrics() -> dict:
    path = settings.resolve_path(settings.drift_summary_path)
    if not path.exists():
        return {"status": "not_computed", "drift_detected": False}
    report = json.loads(path.read_text(encoding="utf-8"))
    DRIFT_SHARE.set(float(report.get("drifted_features_share", 0)))
    DRIFT_DETECTED.set(int(bool(report.get("drift_detected", False))))
    MODEL_PERFORMANCE_DECAY.set(float(report.get("performance_decay", 0)))
    return report


def decision_for(probability: float) -> tuple[str, str]:
    if probability < 0.30:
        return "approve", "low"
    if probability < 0.60:
        return "manual_review", "medium"
    return "reject", "high"


def make_response(
    request: Request, application: CreditApplication, runtime: ModelRuntime
) -> PredictionResponse:
    features = np.array([[getattr(application, name) for name in FEATURE_NAMES]], dtype=np.float32)
    result = runtime.predict(features, request.state.request_id)
    decision, risk_band = decision_for(result.probability)
    PREDICTIONS.labels(result.variant, result.model_version, decision).inc()
    PREDICTION_PROBABILITY.labels(result.variant).observe(result.probability)
    logger.info(
        "Prediction completed",
        extra={
            "request_id": request.state.request_id,
            "model_version": result.model_version,
            "variant": result.variant,
            "decision": decision,
            "cached": result.cached,
        },
    )
    return PredictionResponse(
        request_id=request.state.request_id,
        default_probability=round(result.probability, 6),
        default_score=round(result.probability * 1000),
        decision=decision,
        risk_band=risk_band,
        threshold=settings.decision_threshold,
        model_version=result.model_version,
        variant=result.variant,
        inference_ms=round(result.inference_ms, 4),
        cached=result.cached,
    )


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "service": settings.app_name,
        "version": __version__,
        "docs": "/docs",
        "health": "/health/ready",
    }


@app.get("/health/live", response_model=HealthResponse, tags=["health"])
def live() -> HealthResponse:
    return HealthResponse(status="ok", service=settings.app_name, version=__version__)


@app.get("/health/ready", response_model=HealthResponse, tags=["health"])
def ready(request: Request) -> HealthResponse:
    runtime_loaded = hasattr(request.app.state, "runtime")
    return HealthResponse(
        status="ok" if runtime_loaded else "not_ready",
        service=settings.app_name,
        version=__version__,
        model_loaded=runtime_loaded,
    )


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    update_drift_metrics()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get(f"{settings.api_prefix}/models", response_model=ModelInfoResponse, tags=["models"])
def model_info(request: Request) -> ModelInfoResponse:
    runtime: ModelRuntime = request.app.state.runtime
    return ModelInfoResponse(
        name=runtime.metadata["name"],
        version=runtime.metadata["version"],
        candidate_version=runtime.metadata["candidate_version"],
        format=runtime.metadata["format"],
        feature_names=runtime.metadata["feature_names"],
        threshold=runtime.metadata["threshold"],
        metrics=runtime.metadata["metrics"],
        canary_percent=runtime.canary_percent,
    )


@app.post(f"{settings.api_prefix}/models/reload", tags=["models"])
def reload_models(
    request: Request,
    _: None = Depends(verify_api_key),
) -> dict:
    """Безопасный local/CI promotion: перечитывает metadata и проверенные ONNX-артефакты."""
    runtime: ModelRuntime = request.app.state.runtime
    versions = runtime.reload()
    logger.info(
        "Models reloaded after artifact verification",
        extra={"request_id": request.state.request_id, **versions},
    )
    return {"status": "reloaded", "versions": versions}


@app.post(f"{settings.api_prefix}/predict", response_model=PredictionResponse, tags=["scoring"])
def predict(
    application: CreditApplication,
    request: Request,
    _: None = Depends(verify_api_key),
) -> PredictionResponse:
    return make_response(request, application, request.app.state.runtime)


@app.post(
    f"{settings.api_prefix}/predict/batch", response_model=BatchPredictionResponse, tags=["scoring"]
)
def predict_batch(
    batch: BatchApplicationRequest,
    request: Request,
    _: None = Depends(verify_api_key),
) -> BatchPredictionResponse:
    # Поэлементные ответы сохраняют единый decision-контракт; batch ONNX оптимизирует runtime.
    runtime: ModelRuntime = request.app.state.runtime
    features = np.array(
        [
            [getattr(application, name) for name in FEATURE_NAMES]
            for application in batch.applications
        ],
        dtype=np.float32,
    )
    result = runtime.predict_many(features, request.state.request_id)
    responses = []
    for index, probability in enumerate(result.probability):
        decision, risk_band = decision_for(float(probability))
        PREDICTIONS.labels(result.variant, result.model_version, decision).inc()
        PREDICTION_PROBABILITY.labels(result.variant).observe(float(probability))
        responses.append(
            PredictionResponse(
                request_id=f"{request.state.request_id}-{index}",
                default_probability=round(float(probability), 6),
                default_score=round(float(probability) * 1000),
                decision=decision,
                risk_band=risk_band,
                threshold=settings.decision_threshold,
                model_version=result.model_version,
                variant=result.variant,
                inference_ms=round(result.inference_ms / len(batch.applications), 4),
                cached=False,
            )
        )
    return BatchPredictionResponse(predictions=responses, count=len(responses))


@app.get(f"{settings.api_prefix}/drift/status", tags=["monitoring"])
def drift_status() -> dict:
    return update_drift_metrics()
