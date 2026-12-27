#!/usr/bin/env python3
"""Перевод проверенного candidate в active с сохранением previous_active."""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--confirm-active", action="store_true")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--no-deploy", action="store_true")
    args = parser.parse_args()
    if not args.confirm_active:
        raise SystemExit("Для promotion в active требуется --confirm-active")
    root = args.root.resolve()
    registry_path = root / "models/registry.json"
    previous = json.loads(registry_path.read_text(encoding="utf-8"))
    if previous["status"] not in {"candidate_deployed", "candidate_verified"}:
        raise SystemExit(f"Candidate еще не проверен: {previous['status']}")
    registry = dict(previous)
    registry["previous_active"] = previous["active"]
    registry["active"] = previous["candidate"]
    registry["canary_percent"] = 0
    registry["status"] = "active"
    registry["updated_at"] = datetime.now(UTC).isoformat()
    try:
        write_json(registry_path, registry)
        if not args.no_deploy:
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/deploy/reload_models.py"),
                    "--url",
                    args.url,
                    "--api-key",
                    args.api_key,
                ],
                check=True,
            )
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/deploy/smoke_test.py"),
                    "--url",
                    args.url,
                    "--api-key",
                    args.api_key,
                ],
                check=True,
                cwd=ROOT,
            )
        print(json.dumps({"status": "active", "version": registry["active"]["version"]}, indent=2))
    except Exception:
        write_json(registry_path, previous)
        raise


if __name__ == "__main__":
    main()
