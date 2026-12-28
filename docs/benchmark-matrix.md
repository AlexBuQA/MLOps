# Сводная матрица CPU/GPU benchmark

Обновлено: 2026-12-28T02:10:56.079239+00:00. В таблицу попадают только фактические запуски `benchmark_instance.py`.

| Instance | Device | Runtime | Batch=1 p95, мс | Throughput, объектов/с | Источник |
|---|---|---|---:|---:|---|
| local-cpu-2vcpu | CPU | pytorch | 0.033 | 31165.6 | `reports/instances/local-cpu-2vcpu.json` |
| local-cpu-2vcpu | CPU | onnx | 0.007 | 150594.8 | `reports/instances/local-cpu-2vcpu.json` |
| local-cpu-2vcpu | CPU | onnx_int8 | 0.009 | 7036.5 | `reports/instances/local-cpu-2vcpu.json` |
| yc-staging-cpu-2vcpu | CPU | pytorch | 0.105 | 10934.6 | `reports/instances/yc-staging-cpu-2vcpu.json` |
| yc-staging-cpu-2vcpu | CPU | onnx | 0.020 | 53467.5 | `reports/instances/yc-staging-cpu-2vcpu.json` |
| yc-staging-cpu-2vcpu | CPU | onnx_int8 | 0.026 | 42397.1 | `reports/instances/yc-staging-cpu-2vcpu.json` |

## Как добавить инстанс

1. На каждом CPU/GPU-инстансе выполнить `python scripts/model_training/benchmark_instance.py --device auto --label <INSTANCE>`.
2. Для cloud evidence добавить `--cloud-provider` и `--instance-type`; скрипт сам сохранит файл в `reports/instances/`.
3. После замера скрипт автоматически запустит `collect_benchmarks.py`.
4. Не переносить числа между инстансами и не обозначать GPU как измеренный без CUDA Execution Provider.
