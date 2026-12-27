#!/usr/bin/env python3
"""Benchmark PyTorch/ONNX/INT8: latency, throughput, memory, size, CPU/GPU status."""

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import onnxruntime as ort
import pandas as pd
import psutil
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from credit_scoring.features import FEATURE_NAMES  # noqa: E402
from credit_scoring.model.neural_network import build_from_checkpoint, load_checkpoint  # noqa: E402


def measure(function, batch: np.ndarray, warmup: int, repetitions: int) -> dict:
    for _ in range(warmup):
        function(batch)
    latencies = []
    started = time.perf_counter()
    for _ in range(repetitions):
        tick = time.perf_counter()
        function(batch)
        latencies.append((time.perf_counter() - tick) * 1000)
    total = time.perf_counter() - started
    return {
        "batch_size": int(len(batch)),
        "latency_p50_ms": float(statistics.median(latencies)),
        "latency_p95_ms": float(np.percentile(latencies, 95)),
        "latency_p99_ms": float(np.percentile(latencies, 99)),
        "latency_mean_ms": float(statistics.mean(latencies)),
        "throughput_samples_per_second": float(sum(len(batch) for _ in latencies) / total),
        "repetitions": repetitions,
    }


def markdown_report(report: dict) -> str:
    lines = [
        "# Benchmark инференса",
        "",
        f"Дата: {report['created_at']}. Замеры выполнены автоматически скриптом `scripts/model_training/benchmark.py`.",
        "",
        "## Среда",
        "",
        f"- OS: {report['environment']['platform']}",
        f"- CPU: {report['environment']['cpu']}; логических ядер: {report['environment']['logical_cpus']}",
        f"- RAM: {report['environment']['memory_gib']:.2f} GiB",
        f"- PyTorch: {report['environment']['torch']}; ONNX Runtime: {report['environment']['onnxruntime']}",
        f"- GPU: {report['environment']['gpu_status']}",
        "",
        "## Размер и качество",
        "",
        "| Артефакт | Размер, KiB | ROC AUC | F1 |",
        "|---|---:|---:|---:|",
    ]
    for name, item in report["artifacts"].items():
        metric = report["quality"][name]
        lines.append(
            f"| {name} | {item['size_kib']:.2f} | {metric['roc_auc']:.4f} | {metric['f1']:.4f} |"
        )
    for device, runs in report["benchmarks"].items():
        lines.extend(
            [
                "",
                f"## {device.upper()}",
                "",
                "| Runtime | Batch | p50, мс | p95, мс | p99, мс | Throughput, объектов/с |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for runtime, measurements in runs.items():
            for item in measurements:
                lines.append(
                    f"| {runtime} | {item['batch_size']} | {item['latency_p50_ms']:.3f} | {item['latency_p95_ms']:.3f} | {item['latency_p99_ms']:.3f} | {item['throughput_samples_per_second']:.1f} |"
                )
    lines.extend(
        [
            "",
            "## Матрица инстансов",
            "",
            "| Конфигурация | Статус | Назначение |",
            "|---|---|---|",
            "| Локальный CPU | Измерено в этом отчете | Разработка и CI |",
            "| Yandex Cloud 2 vCPU / 4 GiB | Требует повторного замера в облаке | Staging |",
            "| Yandex Cloud 4 vCPU / 8 GiB | Требует повторного замера в облаке | Production baseline |",
            "| GPU 1 × NVIDIA / 8 GiB | Не измерялось без CUDA | Пакетный инференс больших батчей |",
            "",
            "Для честного сравнения облачных типов инстансов на каждом окружении выполните `python scripts/model_training/benchmark.py --device auto` и сохраните отчет отдельно. GPU не считается доступным, если CUDA Execution Provider отсутствует.",
            "",
            "## Рекомендуемая production-конфигурация",
            "",
            report["recommendation"],
            "",
            "## Воспроизведение",
            "",
            "```bash",
            "python scripts/model_training/benchmark.py --device auto --repetitions 30",
            "python scripts/load_testing/load_test.py --url http://localhost:8000 --requests 300 --concurrency 20",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=["auto", "cpu", "gpu"], default="auto")
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--repetitions", type=int, default=30)
    args = parser.parse_args()
    torch.set_num_threads(2)
    test = pd.read_csv(ROOT / "data/processed/test.csv")
    raw = test[FEATURE_NAMES].to_numpy(np.float32)
    checkpoint = load_checkpoint(ROOT / "models/trained/model.pt")
    training = json.loads((ROOT / "reports/training_metrics.json").read_text(encoding="utf-8"))
    process = psutil.Process()
    baseline_memory = process.memory_info().rss
    checkpoints = {
        "pytorch": ROOT / "models/trained/model.pt",
        "onnx": ROOT / "models/trained/model.onnx",
        "onnx_int8": ROOT / "models/trained/model.quant.onnx",
    }
    report = {
        "created_at": datetime.now(UTC).isoformat(),
        "environment": {
            "platform": platform.platform(),
            "cpu": platform.processor() or platform.machine(),
            "logical_cpus": psutil.cpu_count(),
            "memory_gib": psutil.virtual_memory().total / 1024**3,
            "torch": torch.__version__,
            "onnxruntime": ort.__version__,
            "gpu_status": "CUDA доступна"
            if torch.cuda.is_available()
            else "CUDA недоступна; GPU-замеры не выполнялись",
        },
        "artifacts": {
            name: {"size_kib": path.stat().st_size / 1024} for name, path in checkpoints.items()
        },
        "quality": training["metrics"],
        "benchmarks": {},
    }
    devices = ["cpu"]
    cuda_available = (
        torch.cuda.is_available() and "CUDAExecutionProvider" in ort.get_available_providers()
    )
    if args.device == "gpu" and not cuda_available:
        raise SystemExit("GPU benchmark запрошен, но CUDA/CUDAExecutionProvider недоступны.")
    if cuda_available and args.device in {"auto", "gpu"}:
        devices.append("gpu")
    for device in devices:
        torch_device = "cuda" if device == "gpu" else "cpu"
        model, _, _ = build_from_checkpoint(checkpoint, normalized=True)
        model = model.to(torch_device).eval()
        providers = (
            ["CPUExecutionProvider"]
            if device == "cpu"
            else ["CUDAExecutionProvider", "CPUExecutionProvider"]
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        sessions = {
            "onnx": ort.InferenceSession(str(checkpoints["onnx"]), options, providers=providers),
            "onnx_int8": ort.InferenceSession(
                str(checkpoints["onnx_int8"]), options, providers=providers
            ),
        }

        def torch_run(batch, current_model=model, current_device=torch_device):
            with torch.no_grad():
                output = current_model(torch.from_numpy(batch).to(current_device))
                if current_device == "cuda":
                    torch.cuda.synchronize()
                return output

        report["benchmarks"][device] = {"pytorch": [], "onnx": [], "onnx_int8": []}
        for batch_size in [1, 32, 128]:
            batch = raw[:batch_size]
            report["benchmarks"][device]["pytorch"].append(
                measure(torch_run, batch, args.warmup, args.repetitions)
            )
            for runtime, session in sessions.items():

                def onnx_run(values, current=session):
                    return current.run(None, {"float_input": values})[0]

                report["benchmarks"][device][runtime].append(
                    measure(onnx_run, batch, args.warmup, args.repetitions)
                )
    report["peak_rss_mib"] = max(0, process.memory_info().rss - baseline_memory) / 1024**2
    report["recommendation"] = (
        "Базовый вариант: 2–4 vCPU и 2–4 GiB RAM на backend-pod, 2 реплики, HPA по CPU 60% и по необходимости RPS. "
        "Для небольшой NN сначала используйте ONNX Runtime на CPU; INT8 применяйте как candidate после A/B-проверки, "
        "поскольку выигрыш latency зависит от процессора и размера batch. GPU выделяйте только после измеренного превышения CPU latency SLO."
    )
    (ROOT / "reports/benchmark.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (ROOT / "docs/benchmark.md").write_text(markdown_report(report), encoding="utf-8")
    print(f"Benchmark сохранен: reports/benchmark.json, docs/benchmark.md ({', '.join(devices)})")


if __name__ == "__main__":
    main()
