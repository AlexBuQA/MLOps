# Внешняя приёмка проекта

Локальные проверки не заменяют cloud/GPU/production evidence. Итоговый статус `complete` формируется только при наличии всех фактических подтверждений; `pending_external_evidence` не означает готовность к 50/50.

## 1. CPU/GPU benchmark

На каждом инстансе выполняется отдельный запуск. Evidence нельзя перезаписать без явного `--overwrite`.

```bash
# Cloud CPU
python scripts/model_training/benchmark_instance.py \
  --device cpu --label yc-cpu-4vcpu \
  --cloud-provider yandex --instance-type standard-v3-4vcpu-8gib

# Только реальный CUDA/CUDAExecutionProvider
python scripts/model_training/benchmark_instance.py \
  --device gpu --label yc-gpu-1x \
  --cloud-provider yandex --instance-type gpu-standard-v3
```

Скрипт проверяет наличие фактических замеров всех runtime на требуемом устройстве, сохраняет `reports/instances/<label>.json` и обновляет `docs/benchmark-matrix.md`. При отсутствии CUDA GPU-запуск завершается ошибкой без GPU evidence.

## 2. Terraform и Managed Kubernetes

Нужны cloud credentials, заполненные tfvars, remote state и kubeconfig. `SERVICE_URL` используется для authenticated smoke.

```bash
export SERVICE_URL='https://<STAGING_HOST>'
export API_KEY='<STAGING_API_KEY>'

# Только plan + проверки существующего deployment
bash scripts/deploy/cloud_acceptance.sh staging

# Apply только с двумя явными подтверждениями
APPLY=true CONFIRM_APPLY=YES bash scripts/deploy/cloud_acceptance.sh staging
```

Production запускается аналогично с `SERVICE_URL=https://<PRODUCTION_HOST>`. Evidence сохраняется в `reports/evidence/cloud-<environment>.json`. Файл создается только после успешных Terraform, rollout, HPA, Redis NetworkPolicy и smoke-проверок.

## 3. Live observability и внешнее уведомление

```bash
python scripts/monitoring/verify_observability.py \
  --prometheus 'https://<PROMETHEUS_HOST>' \
  --loki 'https://<LOKI_HOST>' \
  --alertmanager 'https://<ALERTMANAGER_HOST>' \
  --loki-query 'sum(count_over_time({job="credit_scoring_api"}[15m]))' \
  --send-test-alert
```

Проверяются реальные `up`, `credit_scoring_predictions_total`, записи Loki и прием тестового алерта Alertmanager. Сам факт POST в Alertmanager **не подтверждает доставку** во внешний канал.

Для подтверждения доставки receiver должен вернуть отдельный JSON:

```json
{"alertname": "CreditScoringAcceptanceTest", "received": true}
```

Передайте его через `--notification-evidence <path>`. Не помещайте webhook URL, tokens или персональные данные в evidence.

## 4. Ручной GitHub workflow

Запуск: **Actions → external-acceptance → Run workflow**.

- `apply=false` — только Terraform plan; полный статус будет pending.
- `apply=true` — разрешает apply, скрипт дополнительно получает `CONFIRM_APPLY=YES` из workflow.
- `cloud-cpu-benchmark` — отдельный фактический CPU-замер на GitHub-hosted runner `ubuntu-latest`; evidence получает честные метки `github-actions` и `ubuntu-latest`, а не приписывается Yandex Cloud;
- `run_gpu=true` — включает job на доверенном self-hosted runner с labels `self-hosted, gpu`. Не используйте непроверенные self-hosted runners с секретами.

Environment variables/secrets:

- `YC_CLOUD_ID`, `YC_FOLDER_ID`, `API_ALLOWED_CIDRS`, `BUCKET_PREFIX`;
- `YC_IAM_TOKEN`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `GRAFANA_ADMIN_PASSWORD`;
- `KUBECONFIG_STAGING`, `KUBECONFIG_PRODUCTION`, `STAGING_API_KEY`, `PRODUCTION_API_KEY`;
- `STAGING_URL`, `PRODUCTION_URL`, `PROMETHEUS_URL`, `LOKI_URL`, `ALERTMANAGER_URL`;
- опционально `LOKI_QUERY` и `NOTIFICATION_EVIDENCE_JSON`.

Workflow передает evidence между jobs как artifacts и завершается ошибкой, если набора недостаточно.

## 5. CI integration evidence без облачных секретов

Основной workflow `build-test-deploy-monitor` дополнительно запускает:

- `integration-kubernetes` — реальный kind rollout, authenticated smoke, HPA и Redis NetworkPolicy через `scripts/deploy/kind_acceptance.sh`;
- `integration-observability` — реальные Prometheus/Loki/Alertmanager/Promtail и отдельный webhook receiver через `scripts/monitoring/observability_acceptance.sh`.

Artifacts: `kubernetes-kind-evidence` и `observability-local-evidence`. Оба job являются обязательными зависимостями staging deploy. Локально команды также доступны при установленных Docker и kind:

```bash
bash scripts/deploy/kind_acceptance.sh
bash scripts/monitoring/observability_acceptance.sh
```

Эти отчеты явно имеют `managed_kubernetes=false` и `environment=local`. Collector показывает их отдельно в `integration_evidence`, но **не засчитывает** как Managed Cloud или production observability.

### Существующая инфраструктура `netology-diplom`

Репозиторий [AlexBuQA/netology-diplom](https://github.com/AlexBuQA/netology-diplom) добавлен в [deployment.md](deployment.md#11-существующий-кластер-alexbuqanetology-diplom) как источник существующего deployment target. Он содержит Kubespray/self-managed Kubernetes и Nginx-приложение, а не evidence нашей credit-scoring-системы. Его данные не меняют `final_acceptance.json`: сначала нужно развернуть наши images и получить новые rollout/smoke/observability reports. Для закрытия Managed Kubernetes и Terraform checks все равно требуется приёмка модулей из каталога `infrastructure/` этого проекта.

## 6. Итоговый статус

```bash
python scripts/deploy/collect_acceptance.py
```

Проверяются staging/production plan и apply, rollout/smoke/HPA/NetworkPolicy, cloud CPU и GPU benchmarks, live observability, внешнее уведомление, Airflow pipeline и факт запуска в GitHub Actions. Результат: `reports/evidence/final_acceptance.json`.

Для предварительного просмотра недостающих проверок без ошибки:

```bash
python scripts/deploy/collect_acceptance.py --allow-pending
```
