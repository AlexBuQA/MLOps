# Мониторинг и observability

## Локальные URL

- Grafana: `http://localhost:3000` — admin/admin, если `GRAFANA_ADMIN_PASSWORD` не изменен.
- Prometheus: `http://localhost:9090`.
- Alertmanager: `http://localhost:9093`.
- MLflow: `http://localhost:5000`.
- Feature drift: `monitoring/reports/drift_report.html`.
- Target/classification performance: `monitoring/reports/model_performance_report.html`.

## Сигналы

| Класс | Метрика / источник | Реакция |
|---|---|---|
| Доступность | `up`, `/health/ready` | Диагностика pod/model artifact |
| Ошибки | HTTP 5xx ratio | Откат при связи с релизом |
| Latency | HTTP p95 и ONNX histogram | CPU/HPA/threads/variant analysis; SLO 500 мс |
| Решения | predictions по decision/variant | Проверка канала и риск-политики |
| Feature drift | Только 12 input features | Data quality и retrain |
| Target drift | `target_rate_delta` | Проверка поступления target |
| Prediction drift | `prediction`, `default_probability` | Анализ active/candidate |
| Concept drift | Holdout ROC AUC − current ROC AUC | Retrain и quality gate |
| Логи | Loki error/frontend rules | Диагностика по request_id/container |

## Централизованные логи

Используются два независимых канала:

1. Backend JSON file → Promtail → Loki. `request_id` остается в теле записи и не создает high-cardinality label.
2. Docker service discovery через read-only `/var/run/docker.sock` → логи всех Compose containers с labels `service`, `container`, `stream`.

В Kubernetes Promtail собирает CRI logs всех pods. Полные признаки заявки не логируются.

## Алерты

- `monitoring/prometheus/rules/application.yml`: Down, 5xx ratio, p95 >500 мс, reject anomaly, drift, performance decay.
- `monitoring/loki/rules/credit-scoring.yml`: ERROR/CRITICAL backend и frontend stderr через Loki Ruler.
- Kubernetes PrometheusRule: CrashLoop и CPU throttling.
- Локальный receiver показывает алерты в Alertmanager. Для внешнего канала используйте `alertmanager.production.yml` и `render_alertmanager.py`; webhook не коммитится.

## Drift-методология

`reference.csv` — independent holdout, идентичный test.csv. Train/validation в него не входят. Отчеты разделены:

- `DataDriftPreset` только на `FEATURE_NAMES`;
- `TargetDriftPreset` и `ClassificationPreset` отдельно;
- prediction drift только на `prediction/default_probability`;
- performance decay только между holdout reference и current.

Пороги: feature share 0,30; ROC AUC decay 0,03; prediction share 0,50; target rate delta 0,05. `evidently_dataset_drift` и проектный `data_drift_detected` намеренно разделены: второй следует явной бизнес-настройке.

Runbook: `monitoring/RUNBOOK.md`.

## Live acceptance

`scripts/monitoring/verify_observability.py` проверяет фактические Prometheus metrics, Loki logs и Alertmanager API, а по флагу `--send-test-alert` публикует тестовый алерт. Для подтверждения внешней доставки требуется отдельный receiver evidence; одного POST в Alertmanager недостаточно. Команды и формат evidence приведены в [acceptance.md](acceptance.md).

Для воспроизводимой интеграционной проверки без production-секретов:

```bash
bash scripts/monitoring/observability_acceptance.sh
```

Скрипт поднимает реальные Prometheus/Loki/Alertmanager/Promtail и отдельный `notification-receiver`, создает prediction traffic и требует фактического webhook receipt. Результат `observability-local.json` имеет `environment=local` и не засчитывается collector как production evidence. В CI этот сценарий выполняет job `integration-observability`.
