#!/usr/bin/env python3
"""Асинхронный нагрузочный тест API с сохранением фактических p50/p95/p99/RPS."""

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from credit_scoring.features import EXAMPLE_APPLICATION  # noqa: E402


async def worker(
    client: httpx.AsyncClient, semaphore: asyncio.Semaphore, index: int, results: list
):
    payload = dict(EXAMPLE_APPLICATION)
    rng = random.Random(index)
    payload["monthly_income"] = float(rng.randrange(25000, 250000, 1000))
    payload["credit_amount"] = float(rng.randrange(50000, 2000000, 10000))
    payload["debt_to_income"] = round(rng.uniform(0.05, 1.0), 3)
    payload["late_payments_12m"] = rng.randrange(0, 5)
    started = time.perf_counter()
    try:
        async with semaphore:
            response = await client.post("/api/v1/predict", json=payload)
        elapsed = (time.perf_counter() - started) * 1000
        body = (
            response.json()
            if response.headers.get("content-type", "").startswith("application/json")
            else {}
        )
        results.append(
            {
                "status": response.status_code,
                "latency_ms": elapsed,
                "decision": body.get("decision"),
                "variant": body.get("variant"),
            }
        )
    except Exception as error:
        results.append(
            {
                "status": 0,
                "latency_ms": (time.perf_counter() - started) * 1000,
                "error": type(error).__name__,
            }
        )


def markdown(report: dict) -> str:
    return f"""# Нагрузочное тестирование API

Дата: {report["created_at"]}. Тест выполнен против `{report["url"]}`.

| Параметр | Значение |
|---|---:|
| Запросы | {report["requests"]} |
| Concurrency | {report["concurrency"]} |
| Успешные ответы | {report["successful"]} |
| Ошибки | {report["failed"]} |
| Общее время, с | {report["wall_time_seconds"]:.3f} |
| Throughput, запросов/с | {report["throughput_rps"]:.2f} |
| p50, мс | {report["latency_ms"]["p50"]:.3f} |
| p95, мс | {report["latency_ms"]["p95"]:.3f} |
| p99, мс | {report["latency_ms"]["p99"]:.3f} |
| Среднее, мс | {report["latency_ms"]["mean"]:.3f} |

## Распределение решений

```json
{json.dumps(report["decisions"], ensure_ascii=False, indent=2)}
```

## Распределение A/B-трафика

```json
{json.dumps(report["variants"], ensure_ascii=False, indent=2)}
```

Воспроизведение: `python scripts/load_testing/load_test.py --url http://localhost:8000 --requests 300 --concurrency 20`. Если включен `API_KEY`, добавьте `--api-key "$API_KEY"`.
"""


async def run(args) -> dict:
    results = []
    semaphore = asyncio.Semaphore(args.concurrency)
    limits = httpx.Limits(
        max_connections=args.concurrency, max_keepalive_connections=args.concurrency
    )
    started = time.perf_counter()
    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    async with httpx.AsyncClient(
        base_url=args.url.rstrip("/"), timeout=10, limits=limits, headers=headers
    ) as client:
        await asyncio.gather(
            *(worker(client, semaphore, index, results) for index in range(args.requests))
        )
    wall = time.perf_counter() - started
    latencies = [item["latency_ms"] for item in results]
    successful = sum(item["status"] == 200 for item in results)
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "url": args.url,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "successful": successful,
        "failed": args.requests - successful,
        "status_codes": dict(Counter(str(item["status"]) for item in results)),
        "wall_time_seconds": wall,
        "throughput_rps": args.requests / wall,
        "latency_ms": {
            "p50": statistics.median(latencies),
            "p95": float(np.percentile(latencies, 95)),
            "p99": float(np.percentile(latencies, 99)),
            "mean": statistics.mean(latencies),
        },
        "decisions": dict(
            Counter(item.get("decision") for item in results if item.get("decision"))
        ),
        "variants": dict(Counter(item.get("variant") for item in results if item.get("variant"))),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--requests", type=int, default=300)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--api-key", default="")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    (ROOT / "reports/load_test.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (ROOT / "docs/load-test.md").write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
