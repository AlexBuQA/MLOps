# Итоговый отчет по проекту

## 1. Резюме

Проект реализует полный MLOps-цикл кредитного скоринга: synthetic data → NN → ONNX/INT8 → versioned serving → CI/CD → observability → independent drift analysis → retraining → candidate/active lifecycle. Локальные артефакты и тесты самодостаточны; облачный apply и GPU-замеры требуют внешней инфраструктуры.

## 2. Подготовка модели

- NN 12→64→32→1, StandardScaler внутри ONNX graph, early stopping.
- FP32/INT8 ROC AUC 0,7199/0,7187; F1 0,3764/0,3690.
- ONNX 13,03 KiB, INT8 9,09 KiB: уменьшение 30,3%.
- FP32 max abs logit difference 4,77e-07; INT8 проверен отдельно по качеству.
- Batch 1/32/128, p50/p95/p99/throughput и HTTP load test.
- `collect_benchmarks.py` формирует единую матрицу только из фактических отчетов разных инстансов; GPU не выдается за измеренный без CUDA.

## 3. Cloud Infrastructure

- Модули network/kubernetes/storage/monitoring и отдельный bootstrap.
- KMS least-privilege binding `kms.keys.encrypterDecrypter`, explicit dependency.
- Security group: administrator CIDRs, loadbalancer_healthchecks, self, pod/service CIDRs, restricted ICMP.
- CPU autoscale и GPU taint group, private versioned buckets, S3 remote state.
- Helm monitoring с Loki ruler. Terraform validate выполняется для bootstrap/staging/production; при enable_monitoring пароль Grafana обязателен и проверяется на длину.

## 4. Контейнеризация и Kubernetes

- Multi-stage backend/frontend/trainer, optional DVC pull, non-root runtimes.
- Rolling update, probes, resources, restricted Pod Security для backend/frontend/Redis/candidate.
- GHCR imagePullSecrets, API key через Nginx envsubst без попадания в browser.
- ConfigMap/Secret, Ingress, default-deny NetworkPolicy, HPA/PDB, Kustomize overlays.
- Проверены 36 ресурсов staging/production overlays и 6 optional Istio resources: 0 invalid / 0 errors; отсутствующие CRD schemas пропущены явно. Redis ingress NetworkPolicy проверен отдельным semantic test.
- Trainer записывает все outputs от non-root пользователя; Airflow image содержит DVC и kubectl; CI запускает backend/frontend smoke, полный trainer pipeline и DagBag import. Frontend с read-only root filesystem получил отдельный `emptyDir` для генерируемого `/etc/nginx/conf.d/default.conf`.
- `integration-kubernetes` дополнительно выполняет реальный kind rollout Redis/backend/frontend, authenticated smoke, HPA и Redis NetworkPolicy; evidence имеет `managed_kubernetes=false` и не выдается за cloud.

## 5. CI/CD

- test/security/build/integration-kubernetes/integration-observability/staging/production/monitor jobs; оба integration job блокируют staging deploy при ошибке.
- Ruff, pytest, ONNX, DVC, frontend, Terraform, Kubernetes, pip-audit и Trivy.
- Lowercase GHCR namespace, immutable SHA, secrets создаются до rollout; deploy runners устанавливают Python/httpx для smoke.
- Trivy action обновлен до v0.36.0; backend pip-audit чистый. Временные upstream exceptions для orjson, Pillow, двух Airflow core и четырёх kubectl/Go findings задокументированы с compensating controls и сроком пересмотра; остальные findings блокируют CI. Во всех Python runtime-образах setuptools/wheel обновлены до версий с исправленными vendored dependencies; image scan отделен от filesystem secret scan через `scanners: vuln`.
- Authenticated smoke и post-deploy SLO: 5xx ratio 2%, p95 500 мс.
- Rollback вызывается через `bash` и не зависит от executable bit.

## 6. Мониторинг

- HTTP/ONNX/cache/decision/variant/drift/ROC AUC metrics и Grafana dashboard.
- Backend JSON file + Docker service discovery всех containers + Kubernetes CRI logs.
- Loki ruler log-based alerts, Prometheus alerts и Alertmanager.
- Production webhook template рендерится из secret env без записи в Git.
- `integration-observability` проверяет live metrics/logs/Alertmanager и фактическую доставку тестового алерта в отдельный HTTP receiver; receiver evidence обязателен, local environment не засчитывается как production.

## 7. Drift и управление моделями

- Reference — independent holdout, идентичный test; train/validation исключены.
- Отдельные feature, target, prediction drift и classification performance.
- Data drift 4/12 = 33,33%; reference/current ROC AUC 0,7199/0,6713; decay 0,0487 — concept drift обнаружен.
- Target/prediction drift также обнаружены и имеют отдельные пороги.
- Immutable `models/releases/<version>`, independent registry paths, SHA-256 verified reload; изменение уже опубликованного артефакта под той же версией запрещено.
- Stable A/B assignment по заявке, registry-driven canary с optional env override, MLflow registration, candidate deploy/smoke, active promotion и previous_active rollback с остановкой candidate-трафика.

## 8. Автоматизация

- Weekly retraining и hourly new-data/drift trigger.
- Snapshot baseline, data contract, ONNX validation, quality gate, MLflow registration, candidate deployment, DVC push и optional active promotion.
- `TriggerRule.ONE_FAILED` восстанавливает artifacts, registry и training metrics.
- Airflow использует официальный `slim-2.11.1-python3.11` без ненужных Google/Snowflake providers; ML/DVC dependencies разрешаются без конфликтующего global constraints, NumPy закреплен на совместимой версии. Для устранения resolver backtracking зафиксирован MLflow 3.19.0 без optional MCP extra и FastMCP, Uvicorn обновлен до 0.58.0; dry-run полного набора Airflow/train/DVC успешно завершен. Изолированные `pip check` и DagBag import обоих DAG выполнены успешно.
- HPA, Redis fail-open и CPU/GPU node groups.

## 9. Проверки

| Проверка | Результат |
|---|---|
| Pytest | 35 тестов passed |
| Ruff | Format check и All checks passed |
| DVC | Полный repro в стандартной Linux FS; повторный repro без изменений, status up to date; registry/releases persistent; `.dvcignore` исключает `__pycache__` из dependency-хешей |
| API lifecycle | Authenticated candidate reload → smoke → active → previous_active rollback; после rollback 25/25 active и canary 0; registry restored |
| Airflow | Изолированный pip check без broken requirements; DagBag import; 11 task tests от snapshot до candidate/DVC и baseline restore со smoke — passed |
| API security | Prediction без X-API-Key возвращает 401; authenticated smoke проходит |
| Нагрузка | 300/300 успешных; p95 395,862 мс; p99 407,570 мс; 641,79 RPS; active/candidate 267/33 |
| Browser | Presets/reset/nav/submit, console/404 ошибок нет |
| Mobile | 375 px без horizontal overflow |
| Terraform | fmt clean; bootstrap/staging/production valid; provider lockfiles включены; null Grafana password отклоняется при enable_monitoring=true |
| Kubernetes | 54 ресурса в base/staging/production: 48 valid, 0 invalid / 0 errors, 6 optional Istio CRD явно skipped; Redis backend→6379 разрешен |
| Monitoring configs | promtool/amtool, Loki verify-config и Promtail check-syntax — passed; реальный local Alertmanager→webhook receiver test — passed (`reports/alert_webhook_test.json`) |
| Containers | Hadolint — без findings; CI включает runtime smoke и полный trainer pipeline |
| Security | Backend pip-audit — clean; train/DVC — задокументированные upstream exceptions; Airflow/kubectl — только ограниченные exceptions с trusted inputs до 2027-01-31, остальные findings blocking |
| Compose/Actions/Dependabot | JSON Schema validation passed |
| External acceptance | CPU evidence wrapper и отдельный GitHub cloud-cpu-benchmark job — passed; GPU negative path без evidence — passed; collector выдает pending при неполных данных |
| CI integration | Kind rollout/HPA/NetworkPolicy/authenticated smoke и live observability/webhook receiver автоматизированы; отчеты изолированы от Managed Cloud/production evidence |

Доказательства lifecycle: `reports/model_lifecycle_test.json`; полного Airflow task pipeline и baseline restore: `reports/airflow_task_test.json`.

## 10. Внешние проверки, не подменяемые кодом

- Terraform plan/apply и Managed Kubernetes deploy на вашем cloud account.
- GPU benchmark и повторные CPU benchmarks на выбранных cloud instance types.
- Реальный production webhook Alertmanager и полный Airflow scheduler runtime.

Для этих проверок включены конфигурации, runbooks и автоматические сборщики доказательств. Они не заявлены как выполненные в локальной среде.

Добавлен законченный внешний acceptance-контур: `benchmark_instance.py` для отдельных CPU/GPU evidence, `cloud_acceptance.sh` с защищенным apply, `verify_observability.py` для live-проверок, ручной `external-acceptance.yml` и `collect_acceptance.py`. Итоговый `complete` возможен только при наличии staging/production, cloud CPU/GPU, observability, external notification, Airflow и GitHub Actions evidence. Текущий `reports/evidence/final_acceptance.json` честно имеет статус `pending_external_evidence`. Подробности: `docs/acceptance.md`.
