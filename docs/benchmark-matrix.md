# Сводная матрица CPU/GPU benchmark

Обновлено: 2026-12-20T20:46:23.184930+00:00. В таблицу попадают только фактические запуски `benchmark_instance.py`.

| Instance | Device | Runtime | Batch=1 p95, мс | Throughput, объектов/с | Источник |
|---|---|---|---:|---:|---|
| local-cpu-2vcpu | CPU | pytorch | 0.033 | 31165.6 | `reports/instances/local-cpu-2vcpu.json` |
| local-cpu-2vcpu | CPU | onnx | 0.007 | 150594.8 | `reports/instances/local-cpu-2vcpu.json` |
| local-cpu-2vcpu | CPU | onnx_int8 | 0.009 | 7036.5 | `reports/instances/local-cpu-2vcpu.json` |

## Как добавить инстанс

1. На каждом CPU/GPU-инстансе выполнить `python scripts/model_training/benchmark_instance.py --device auto --label <INSTANCE>`.
2. Для cloud evidence добавить `--cloud-provider` и `--instance-type`; скрипт сам сохранит файл в `reports/instances/`.
3. После замера скрипт автоматически запустит `collect_benchmarks.py`.
4. Не переносить числа между инстансами и не обозначать GPU как измеренный без CUDA Execution Provider.
