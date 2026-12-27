#!/usr/bin/env python3
"""Минимальный webhook receiver для фактической проверки доставки Alertmanager."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ALERT_NAME = "CreditScoringAcceptanceTest"


def accepted_alertnames(payload: dict) -> list[str]:
    """Возвращает только реально полученные firing-алерты без webhook secrets."""
    return [
        alert.get("labels", {}).get("alertname", "")
        for alert in payload.get("alerts", [])
        if alert.get("status") == "firing" and alert.get("labels", {}).get("alertname")
    ]


class NotificationHandler(BaseHTTPRequestHandler):
    output: Path

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/health":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/alert":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length))
            names = accepted_alertnames(payload)
            if ALERT_NAME not in names:
                self.send_error(400, "Acceptance alert not found")
                return
            evidence = {"alertname": ALERT_NAME, "received": True}
            self.output.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.output.with_suffix(self.output.suffix + ".tmp")
            temporary.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            temporary.replace(self.output)
            self.send_response(204)
            self.end_headers()
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_error(400, str(exc))

    def log_message(self, format_string: str, *args) -> None:
        print(f"notification-receiver: {format_string % args}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    NotificationHandler.output = args.output
    server = ThreadingHTTPServer((args.listen, args.port), NotificationHandler)
    print(f"Listening on {args.listen}:{args.port}; evidence: {args.output}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
