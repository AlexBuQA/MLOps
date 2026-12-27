"""Необязательный Redis-кэш с fail-open поведением."""

import hashlib
import json
import logging

import numpy as np

logger = logging.getLogger(__name__)


class PredictionCache:
    def __init__(self, enabled: bool, url: str, ttl_seconds: int):
        self.enabled = enabled
        self.url = url
        self.ttl_seconds = ttl_seconds
        self._client = None
        self._available = enabled

    @property
    def client(self):
        if self._client is None and self._available:
            import redis

            self._client = redis.Redis.from_url(
                self.url, decode_responses=True, socket_connect_timeout=0.15, socket_timeout=0.15
            )
        return self._client

    @staticmethod
    def key(model_version: str, features: np.ndarray) -> str:
        payload = json.dumps(features.tolist(), separators=(",", ":"))
        digest = hashlib.sha256(payload.encode()).hexdigest()
        return f"credit-scoring:{model_version}:{digest}"

    def get(self, key: str) -> float | None:
        if not self._available:
            return None
        try:
            value = self.client.get(key)
            return None if value is None else float(value)
        except Exception as error:  # Redis не должен останавливать скоринг
            self._available = False
            logger.warning("Redis cache disabled after read error: %s", type(error).__name__)
            return None

    def set(self, key: str, probability: float) -> None:
        if not self._available:
            return
        try:
            self.client.setex(key, self.ttl_seconds, str(probability))
        except Exception as error:
            self._available = False
            logger.warning("Redis cache disabled after write error: %s", type(error).__name__)
