#!/usr/bin/env python3
"""Запуск benchmark на конкретном инстансе и сохранение проверяемого evidence."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def validate_report(report: dict, requested_device: str) -> None:
    """Не позволяет выдать CPU-only или пустой отчет за замер нужного устройства."""
    benchmarks = report.get("benchmarks", {})
    required_device = "gpu" if requested_device == "gpu" else "cpu"
    if required_device not in benchmarks:
        raise ValueError(f"В benchmark отсутствует фактический {required_device.upper()}-замер")
    for runtime in ["pytorch", "onnx", "onnx_int8"]:
        measurements = benchmarks[required_device].get(runtime, [])
        if not measurements or any(item.get("repetitions", 0) <= 0 for item in measurements):
            raise ValueError(f"Неполный {required_device.upper()} benchmark для {runtime}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--label", required=True, help="Уникальное имя инстанса, например yc-cpu-2vcpu"
    )
    parser.add_argument("--device", choices=["auto", "cpu", "gpu"], default="auto")
    parser.add_argument("--cloud-provider", default="")
    parser.add_argument("--instance-type", default="")
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.label):
        raise SystemExit("label может содержать только буквы, цифры, точку, дефис и underscore")
    destination = ROOT / "reports/instances" / f"{args.label}.json"
    if destination.exists() and not args.overwrite:
        raise SystemExit(
            f"Evidence уже существует: {destination}. Используйте новый label или --overwrite"
        )
    try:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/model_training/benchmark.py"),
                "--device",
                args.device,
                "--warmup",
                str(args.warmup),
                "--repetitions",
                str(args.repetitions),
            ],
            cwd=ROOT,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            f"Benchmark завершился ошибкой; evidence не сохранен: {error.returncode}"
        ) from error
    source = ROOT / "reports/benchmark.json"
    report = json.loads(source.read_text(encoding="utf-8"))
    validate_report(report, args.device)
    report["instance_label"] = args.label
    report["cloud_provider"] = args.cloud_provider
    report["instance_type"] = args.instance_type
    report["requested_device"] = args.device
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/model_training/collect_benchmarks.py")],
        cwd=ROOT,
        check=True,
    )
    print(f"INSTANCE BENCHMARK OK: {destination}")


if __name__ == "__main__":
    main()
