# Benchmark инференса

Дата: 2026-12-20T20:42:41.332142+00:00. Замеры выполнены автоматически скриптом `scripts/model_training/benchmark.py`.

## Среда

- OS: Linux-6.18.62-x86_64-with-glibc2.36
- CPU: x86_64; логических ядер: 2
- RAM: 3.91 GiB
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
| pytorch | 1 | 0.031 | 0.034 | 0.058 | 30560.4 |
| pytorch | 32 | 0.043 | 0.044 | 0.047 | 744982.4 |
| pytorch | 128 | 0.053 | 0.058 | 0.061 | 2398018.6 |
| onnx | 1 | 0.006 | 0.006 | 0.006 | 164086.9 |
| onnx | 32 | 0.010 | 0.011 | 0.019 | 3098973.5 |
| onnx | 128 | 0.015 | 0.015 | 0.015 | 8573323.1 |
| onnx_int8 | 1 | 0.008 | 0.008 | 0.014 | 118259.2 |
| onnx_int8 | 32 | 0.011 | 0.012 | 0.016 | 2774245.7 |
| onnx_int8 | 128 | 0.018 | 0.019 | 0.019 | 6918794.3 |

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
