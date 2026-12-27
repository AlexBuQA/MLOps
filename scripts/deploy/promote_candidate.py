#!/usr/bin/env python3
"""Проверка approval, deployment нового candidate и authenticated smoke."""

import argparse
import json
import os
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
    parser.add_argument("--url", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    parser.add_argument("--api-key", default=os.getenv("API_KEY", ""))
    parser.add_argument("--kubernetes-namespace", default="")
    parser.add_argument("--candidate-image", default=os.getenv("CANDIDATE_IMAGE", ""))
    parser.add_argument("--no-deploy", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    approval_path = root / "models/promotion/approved.json"
    registry_path = root / "models/registry.json"
    approval = json.loads(approval_path.read_text(encoding="utf-8"))
    metadata = json.loads((root / "models/metadata.json").read_text(encoding="utf-8"))
    if approval["status"] != "approved_for_canary" or approval["version"] != metadata["version"]:
        raise SystemExit("Approval отсутствует или относится к другой версии модели")
    previous_registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry = dict(previous_registry)
    candidate = registry["candidate"]
    for key in ["path", "metadata_path"]:
        if not (root / candidate[key]).exists():
            raise SystemExit(f"Candidate artifact not found: {candidate[key]}")
    try:
        if not args.no_deploy:
            if args.kubernetes_namespace:
                if not args.candidate_image:
                    raise SystemExit("--candidate-image обязателен для Kubernetes deployment")
                subprocess.run(
                    [
                        "kubectl",
                        "-n",
                        args.kubernetes_namespace,
                        "set",
                        "image",
                        "deployment/credit-scoring-api-candidate",
                        f"api={args.candidate_image}",
                    ],
                    check=True,
                )
                subprocess.run(
                    [
                        "kubectl",
                        "-n",
                        args.kubernetes_namespace,
                        "rollout",
                        "status",
                        "deployment/credit-scoring-api-candidate",
                        "--timeout=300s",
                    ],
                    check=True,
                )
            else:
                command = [
                    sys.executable,
                    str(ROOT / "scripts/deploy/reload_models.py"),
                    "--url",
                    args.url,
                    "--api-key",
                    args.api_key,
                ]
                subprocess.run(command, check=True)
            smoke = [
                sys.executable,
                str(ROOT / "scripts/deploy/smoke_test.py"),
                "--url",
                args.url,
                "--api-key",
                args.api_key,
            ]
            subprocess.run(smoke, check=True, cwd=ROOT)
        registry["status"] = "candidate_deployed" if not args.no_deploy else "candidate_verified"
        registry["updated_at"] = datetime.now(UTC).isoformat()
        write_json(registry_path, registry)
        release = {
            "version": candidate["version"],
            "status": registry["status"],
            "active_version": registry["active"]["version"],
            "canary_percent": registry["canary_percent"],
            "created_at": registry["updated_at"],
        }
        write_json(root / "reports/candidate_release.json", release)
        print(json.dumps(release, ensure_ascii=False, indent=2))
    except Exception:
        write_json(registry_path, previous_registry)
        raise


if __name__ == "__main__":
    main()
