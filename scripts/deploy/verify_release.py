#!/usr/bin/env python3
"""Мониторинг после релиза: authenticated smoke + SLO error ratio/latency."""

import argparse
import subprocess
import sys
import time

import httpx


def prometheus_value(client: httpx.Client, query: str) -> float:
    response = client.get("/api/v1/query", params={"query": query})
    response.raise_for_status()
    result = response.json()["data"]["result"]
    return float(result[0]["value"][1]) if result else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--prometheus", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--checks", type=int, default=3)
    parser.add_argument("--interval", type=int, default=20)
    parser.add_argument("--latency-slo", type=float, default=0.50)
    args = parser.parse_args()
    for attempt in range(1, args.checks + 1):
        command = [sys.executable, "scripts/deploy/smoke_test.py", "--url", args.url]
        if args.api_key:
            command.extend(["--api-key", args.api_key])
        subprocess.run(command, check=True)
        if args.prometheus:
            with httpx.Client(base_url=args.prometheus, timeout=5) as client:
                error_ratio = prometheus_value(
                    client,
                    'sum(rate(credit_scoring_http_requests_total{status=~"5.."}[5m])) / clamp_min(sum(rate(credit_scoring_http_requests_total[5m])), 0.001)',
                )
                latency = prometheus_value(
                    client,
                    'histogram_quantile(0.95, sum by (le) (rate(credit_scoring_http_request_duration_seconds_bucket{path="/api/v1/predict"}[5m])))',
                )
                if error_ratio > 0.02 or latency > args.latency_slo:
                    raise SystemExit(
                        f"SLO FAILED: 5xx ratio={error_ratio:.4f}, p95={latency:.4f}s, "
                        f"thresholds=0.02/{args.latency_slo:.3f}s"
                    )
        print(f"Release check {attempt}/{args.checks} passed")
        if attempt < args.checks:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
