# Архитектура системы

## Назначение

Система выполняет скоринг синтетической кредитной заявки нейронной сетью, отдает вероятность дефолта и решение риск-политики, а также поддерживает полный цикл: воспроизводимое обучение → проверка → доставка → эксплуатация → дрифт → переобучение.

## Контекстная схема

```mermaid
flowchart LR
  U[Андеррайтер / клиент API] --> F[Frontend / Nginx]
  F --> B[FastAPI / ONNX Runtime]
  B --> R[(Redis cache)]
  B --> M[Prometheus metrics]
  B --> L[JSON logs]
  T[PyTorch training] --> O[ONNX + INT8]
  O --> B
  DVC[DVC pipeline] --> T
  T --> ML[MLflow]
  E[Evidently] --> A[Airflow]
  A --> T
  M --> P[Prometheus]
  P --> G[Grafana]
  L --> LO[Loki / Promtail]
  LO --> G
  CI[GitHub Actions] --> C[GHCR]
  C --> K[Managed Kubernetes]
  B --> K
```

## Runtime-контур

1. Frontend отправляет 12 числовых признаков в `/api/v1/predict`.
2. Pydantic проверяет диапазоны и согласованность стажа/истории с возрастом.
3. `ModelRuntime` выбирает active/candidate по SHA-256 от сериализованной заявки: variant стабилен для одинаковых признаков и не зависит от `request_id`. Active и candidate загружаются из independent immutable release paths.
4. При включенном Redis ключ содержит версию модели и хэш признаков. Ошибка Redis не прерывает скоринг.
5. StandardScaler включен в ONNX-граф, поэтому отдельный Python-preprocessing в сервисе не нужен.
6. Sigmoid преобразует logit в вероятность. Решение: `<0.30` — approve, `0.30–0.60` — manual review, `>=0.60` — reject.
7. Метрики, request_id, версия и variant попадают в observability-контур. Полные признаки в логи не пишутся.

## ML-контур

- Данные: 6 000 синтетических строк, фиксированный seed; train/validation/test разделены стратифицированно.
- Модель: PyTorch `12 → 64 → 32 → 1`, ReLU, Dropout 0.1, BCEWithLogitsLoss с взвешиванием классов.
- Артефакты: checkpoint, ONNX FP32, ONNX dynamic INT8, metadata, registry, метрики и отчеты.
- Проверки: ONNX checker, численный parity, метрики качества, latency/throughput/size benchmark.
- Версии: immutable `models/releases/<version>`, independent active/candidate в registry, MLflow registration и immutable Git SHA для container image.
- Reload: проверка SHA-256/bytes перед атомарной заменой sessions; `previous_active` для model-level rollback.
- Дрифт: раздельные feature/target/prediction reports и ROC AUC decay на independent holdout.
- Переобучение: weekly Airflow DAG и hourly new data → drift → trigger; quality gate → register → candidate deploy → optional active promotion.

## Инфраструктурный контур

- Terraform: VPC/subnets/security group, Managed Kubernetes, CPU/GPU node groups, Object Storage, Helm monitoring.
- Kubernetes: rolling update, startup/readiness/liveness probes, non-root containers, read-only root FS, NetworkPolicy, HPA, PDB.
- CD: staging → production environment → post-deploy SLO checks → rollback.
- Canary: веса Istio 10/25/50/100 либо Flagger; shadow — отдельная альтернатива, не одновременно с canary.

## Потоки данных и секреты

- В Git не попадают `.env`, tfvars, kubeconfig, ключи Object Storage и реальные API keys.
- Remote state хранится в приватном versioned Object Storage bucket; доступ — через static access key в environment CI.
- Секреты приложения создаются через CD/External Secrets; `secret.example.yaml` не применяется Kustomize.
- В демо нет персональных данных. Для промышленного внедрения требуются отдельные DPIA, модельный риск-ревью, политика хранения и контроль доступа.

## Границы отказоустойчивости

- Две и более реплики backend, `maxUnavailable: 0`, PDB и HPA защищают rolling update и нагрузку.
- Redis — необязательный кэш, не источник истины; его отказ не блокирует выдачу.
- Для production Redis и stateful monitoring требуются PVC/ managed-замена и резервное копирование.
- GPU — отдельный node group с taint; основной API остается CPU-only.
