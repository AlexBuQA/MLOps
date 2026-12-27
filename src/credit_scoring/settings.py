"""Конфигурация приложения через переменные окружения."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    app_env: str = "development"
    app_name: str = "Credit Scoring MLOps"
    api_prefix: str = "/api/v1"
    model_path: Path = Path("models/trained/model.onnx")
    candidate_model_path: Path = Path("models/trained/model.quant.onnx")
    metadata_path: Path = Path("models/metadata.json")
    registry_path: Path = Path("models/registry.json")
    canary_percent: int = Field(default=10, ge=0, le=100)
    decision_threshold: float = Field(default=0.5, gt=0, lt=1)
    api_key: str = ""
    cors_origins: str = (
        "http://localhost:8080,http://127.0.0.1:8080,"
        "http://localhost:8081,http://127.0.0.1:8081,"
        "http://localhost:5500,http://127.0.0.1:5500"
    )
    redis_url: str = "redis://localhost:6379/0"
    redis_enabled: bool = False
    cache_ttl_seconds: int = Field(default=300, ge=1, le=86400)
    ort_intra_threads: int = Field(default=2, ge=1, le=32)
    ort_inter_threads: int = Field(default=1, ge=1, le=16)
    log_level: str = "INFO"
    log_file: Path = Path("logs/app.log")
    drift_share_threshold: float = Field(default=0.30, ge=0, le=1)
    performance_decay_threshold: float = Field(default=0.03, ge=0, le=1)
    drift_summary_path: Path = Path("reports/drift_summary.json")

    def resolve_path(self, path: Path) -> Path:
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
