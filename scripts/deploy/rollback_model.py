#!/usr/bin/env python3
"""Model-level rollback на previous_active с проверкой reload."""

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
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--no-deploy", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    registry_path = root / "models/registry.json"
    previous = json.loads(registry_path.read_text(encoding="utf-8"))
    if not previous.get("previous_active"):
        raise SystemExit("previous_active отсутствует: откат невозможен")
    registry = dict(previous)
    registry["active"] = previous["previous_active"]
    registry["previous_active"] = previous["active"]
    registry["canary_percent"] = 0
    registry["status"] = "rolled_back"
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
        print(
            json.dumps(
                {"status": "rolled_back", "version": registry["active"]["version"]}, indent=2
            )
        )
    except Exception:
        write_json(registry_path, previous)
        raise


if __name__ == "__main__":
    main()
