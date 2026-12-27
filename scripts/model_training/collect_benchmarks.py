#!/usr/bin/env python3
"""Сводный benchmark-matrix из фактических отчетов разных CPU/GPU-инстансов."""

import json
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports/instances"
REPORTS.mkdir(parents=True, exist_ok=True)
records = []
for path in sorted(REPORTS.glob("*.json")):
    payload = json.loads(path.read_text(encoding="utf-8"))
    label = payload.get("instance_label", path.stem)
    for device, runtimes in payload.get("benchmarks", {}).items():
        for runtime, measurements in runtimes.items():
            single = next((item for item in measurements if item["batch_size"] == 1), None)
            if single:
                records.append(
                    {
                        "instance": label,
                        "device": device.upper(),
                        "runtime": runtime,
                        "p95_ms": single["latency_p95_ms"],
                        "throughput": single["throughput_samples_per_second"],
                        "source": str(path.relative_to(ROOT)),
                    }
                )
lines = [
    "# Сводная матрица CPU/GPU benchmark",
    "",
    f"Обновлено: {datetime.now(UTC).isoformat()}. В таблицу попадают только фактические запуски `benchmark_instance.py`.",
    "",
    "| Instance | Device | Runtime | Batch=1 p95, мс | Throughput, объектов/с | Источник |",
    "|---|---|---|---:|---:|---|",
]
if not records:
    lines.append(
        "| Нет отдельных cloud-отчетов | — | — | — | — | Локальный отчет: `reports/benchmark.json` |"
    )
for row in records:
    lines.append(
        f"| {row['instance']} | {row['device']} | {row['runtime']} | {row['p95_ms']:.3f} | {row['throughput']:.1f} | `{row['source']}` |"
    )
lines.extend(
    [
        "",
        "## Как добавить инстанс",
        "",
        "1. На каждом CPU/GPU-инстансе выполнить `python scripts/model_training/benchmark_instance.py --device auto --label <INSTANCE>`.",
        "2. Для cloud evidence добавить `--cloud-provider` и `--instance-type`; скрипт сам сохранит файл в `reports/instances/`.",
        "3. После замера скрипт автоматически запустит `collect_benchmarks.py`.",
        "4. Не переносить числа между инстансами и не обозначать GPU как измеренный без CUDA Execution Provider.",
        "",
    ]
)
output = ROOT / "docs/benchmark-matrix.md"
output.write_text("\n".join(lines), encoding="utf-8")
print(f"Сохранено {len(records)} фактических записей: {output}")
