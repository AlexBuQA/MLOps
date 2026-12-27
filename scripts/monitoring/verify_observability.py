#!/usr/bin/env python3
"""Live-проверка Prometheus, Loki и Alertmanager без фальсификации external receipt."""

import argparse
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
ALERT_NAME = "CreditScoringAcceptanceTest"


def query_value(client: httpx.Client, base_url: str, query: str) -> float:
    response = client.get(f"{base_url.rstrip('/')}/api/v1/query", params={"query": query})
    response.raise_for_status()
    result = response.json().get("data", {}).get("result", [])
    return float(result[0]["value"][1]) if result else 0.0


def loki_count(client: httpx.Client, base_url: str, query: str) -> float:
    response = client.get(f"{base_url.rstrip('/')}/loki/api/v1/query", params={"query": query})
    response.raise_for_status()
    result = response.json().get("data", {}).get("result", [])
    return float(result[0]["value"][1]) if result else 0.0


def notification_received(path: Path | None) -> bool:
    if path is None or not path.exists():
        return False
    evidence = json.loads(path.read_text(encoding="utf-8"))
    return evidence.get("received") is True and evidence.get("alertname") == ALERT_NAME


def required_checks(send_test_alert: bool, notification_evidence: Path | None) -> list[str]:
    required = ["prometheus_metrics", "loki_logs", "alertmanager_reachable"]
    if send_test_alert:
        required.append("test_alert_accepted")
    if notification_evidence is not None:
        required.append("external_notification_verified")
    return required


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prometheus", required=True)
    parser.add_argument("--loki", required=True)
    parser.add_argument("--alertmanager", required=True)
    parser.add_argument(
        "--loki-query",
        default='sum(count_over_time({job="credit_scoring_api"}[15m]))',
    )
    parser.add_argument("--send-test-alert", action="store_true")
    parser.add_argument("--notification-evidence", type=Path)
    parser.add_argument(
        "--environment", choices=["local", "staging", "production"], default="production"
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports/evidence/observability-production.json",
    )
    args = parser.parse_args()
    checks = {
        "prometheus_metrics": False,
        "loki_logs": False,
        "alertmanager_reachable": False,
        "test_alert_accepted": False,
        "external_notification_verified": False,
    }
    error = ""
    try:
        with httpx.Client(timeout=args.timeout) as client:
            checks["prometheus_metrics"] = (
                query_value(client, args.prometheus, 'sum(up{job="credit-scoring-api"})') > 0
                and query_value(client, args.prometheus, "sum(credit_scoring_predictions_total)")
                > 0
            )
            checks["loki_logs"] = loki_count(client, args.loki, args.loki_query) > 0
            response = client.get(f"{args.alertmanager.rstrip('/')}/api/v2/alerts")
            response.raise_for_status()
            checks["alertmanager_reachable"] = isinstance(response.json(), list)
            if args.send_test_alert:
                now = datetime.now(UTC)
                alert = {
                    "labels": {"alertname": ALERT_NAME, "severity": "info", "job": "acceptance"},
                    "annotations": {"summary": "External observability acceptance test"},
                    "startsAt": now.isoformat(),
                    "endsAt": (now + timedelta(minutes=5)).isoformat(),
                }
                response = client.post(
                    f"{args.alertmanager.rstrip('/')}/api/v2/alerts", json=[alert]
                )
                response.raise_for_status()
                for _ in range(10):
                    alerts = client.get(f"{args.alertmanager.rstrip('/')}/api/v2/alerts")
                    alerts.raise_for_status()
                    if any(item["labels"].get("alertname") == ALERT_NAME for item in alerts.json()):
                        checks["test_alert_accepted"] = True
                        break
                    time.sleep(1)
            checks["external_notification_verified"] = notification_received(
                args.notification_evidence
            )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    required = required_checks(args.send_test_alert, args.notification_evidence)
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "environment": args.environment,
        "status": "passed" if all(checks[name] for name in required) and not error else "failed",
        "checks": checks,
        "error": error,
        "note": "External receipt подтверждается только отдельным evidence от notification receiver.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
