# Benchmark инференса

Дата: 2026-12-28T02:10:55.384450+00:00. Замеры выполнены автоматически скриптом `scripts/model_training/benchmark.py`.

## Среда

- OS: Linux-5.15.0-208-generic-x86_64-with-glibc2.41
- CPU: x86_64; логических ядер: 2
- RAM: 3.82 GiB
- PyTorch: 2.13.0+cpu; ONNX Runtime: 1.32.0
- GPU: CUDA недоступна; GPU-замеры не выполнялись

## Размер и качество

| Артефакт | Размер, KiB | ROC AUC | F1 |
|---|---:|---:|---:|
| pytorch | 14.92 | 0.7199 | 0.3764 |
| onnx | 13.03 | 0.7199 | 0.3764 |
| onnx_int8 | 9.09 | 0.7187 | 0.3690 |

## CPU

| Runtime | Batch | p50, мс | p95, мс | p99, мс | Throughput, объектов/с |
|---|---:|---:|---:|---:|---:|
| pytorch | 1 | 0.088 | 0.105 | 0.117 | 10934.6 |
| pytorch | 32 | 0.115 | 0.124 | 0.128 | 275197.4 |
| pytorch | 128 | 0.130 | 5.294 | 7.585 | 135927.9 |
| onnx | 1 | 0.017 | 0.020 | 0.031 | 53467.5 |
| onnx | 32 | 0.029 | 0.033 | 0.034 | 1091603.7 |
| onnx | 128 | 0.049 | 0.053 | 0.094 | 2479590.2 |
| onnx_int8 | 1 | 0.023 | 0.026 | 0.027 | 42397.1 |
| onnx_int8 | 32 | 0.038 | 0.040 | 0.066 | 803348.6 |
| onnx_int8 | 128 | 0.067 | 0.070 | 0.097 | 1865546.6 |

## Матрица инстансов

| Конфигурация | Статус | Назначение |
|---|---|---|
| Локальный CPU | Измерено в этом отчете | Разработка и CI |
| Yandex Cloud 2 vCPU / 4 GiB | Требует повторного замера в облаке | Staging |
| Yandex Cloud 4 vCPU / 8 GiB | Требует повторного замера в облаке | Production baseline |
| GPU 1 × NVIDIA / 8 GiB | Не измерялось без CUDA | Пакетный инференс больших батчей |

Для честного сравнения облачных типов инстансов на каждом окружении выполните `python scripts/model_training/benchmark.py --device auto` и сохраните отчет отдельно. GPU не считается доступным, если CUDA Execution Provider отсутствует.

## Рекомендуемая production-конфигурация

Базовый вариант: 2–4 vCPU и 2–4 GiB RAM на backend-pod, 2 реплики, HPA по CPU 60% и по необходимости RPS. Для небольшой NN сначала используйте ONNX Runtime на CPU; INT8 применяйте как candidate после A/B-проверки, поскольку выигрыш latency зависит от процессора и размера batch. GPU выделяйте только после измеренного превышения CPU latency SLO.

## Воспроизведение

```bash
python scripts/model_training/benchmark.py --device auto --repetitions 30
python scripts/load_testing/load_test.py --url http://localhost:8000 --requests 300 --concurrency 20
```
