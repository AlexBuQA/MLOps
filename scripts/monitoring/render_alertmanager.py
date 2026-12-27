#!/usr/bin/env python3
"""Рендер production Alertmanager config без записи webhook в Git."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
url = os.getenv("ALERT_WEBHOOK_URL", "")
if not url.startswith("https://") or "example" in url:
    raise SystemExit("Задайте реальный ALERT_WEBHOOK_URL с https://")
template = ROOT / "monitoring/alertmanager/alertmanager.production.yml"
output = ROOT / "monitoring/alertmanager/alertmanager.rendered.yml"
output.write_text(
    template.read_text(encoding="utf-8").replace("${ALERT_WEBHOOK_URL}", url), encoding="utf-8"
)
output.chmod(0o600)
print(f"Rendered {output}; файл исключен из Git")
