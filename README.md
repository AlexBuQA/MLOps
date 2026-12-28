# Промышленное развертывание кредитной скоринговой системы с полным MLOps-циклом

<!-- PRODUCTION-STATUS:START -->
## Статус production-развёртывания

> **28.12.2026:** Staging и CI/CD работают. Production-инфраструктура создана, но внешний Kubernetes API управляемого кластера пока недоступен из разрешённой администраторской сети. Причина расследуется совместно с поддержкой Yandex Cloud: [обращение CF086404](https://support.yandex.cloud/tickets/CF086404).
>
> Production rollout, production acceptance evidence и production observability будут выполнены после восстановления подключения к API. Production workload ещё не развёрнут; работающий staging этой проблемой не затронут.
<!-- PRODUCTION-STATUS:END -->


Итоговый проект по дисциплине «Автоматизация процессов доставки и развертывания моделей машинного обучения».

Автор: **Александра Бужор**. Стек: PyTorch, ONNX Runtime, FastAPI, DVC, Docker, Kubernetes, Terraform / Yandex Cloud, GitHub Actions, Prometheus, Grafana, Loki, Evidently AI, Airflow, MLflow, Redis.

> Проект самодостаточен: модель, synthetic datasets, метрики и benchmark-отчеты уже включены. Для локальной проверки не нужны облако, GPU, реальные данные или внешние API. Это учебная система, а не модель для реальных кредитных решений.

## Что реализовано

- NN `12 → 64 → 32 → 1`, обучение с early stopping и единым preprocessing внутри ONNX-графа.
- ONNX FP32 и dynamic INT8, численная валидация, метрики качества, benchmark CPU и поддержка GPU-замера на CUDA-хосте.
- FastAPI single/batch inference, доменная валидация, stable A/B active/candidate, Redis fail-open cache.
- Immutable releases в `models/releases/<version>`, verified reload, candidate→active promotion и previous_active rollback.
- Отдельный адаптивный frontend с реальным сценарием скоринга, статусами модели и дрифта.
- Multi-stage Docker images для backend/frontend/trainer, DVC-стадия, non-root runtime.
- Модульный Terraform: VPC, Managed Kubernetes CPU/GPU, Storage, Monitoring, remote state в Object Storage.
- Kubernetes rolling update, ConfigMap/Secret contract, Service/Ingress, NetworkPolicy, HPA, PDB, ServiceMonitor.
- GitHub Actions: build → test → security → Kubernetes/observability integration → staging → production → monitor → rollback; Trivy и pip-audit.
- Prometheus/Grafana/Loki/Promtail/Alertmanager, готовый dashboard, алерты, runbook и реальная CI-проверка webhook-доставки.
- Evidently feature/target/prediction drift на independent holdout, concept drift через ROC AUC decay.
- Airflow scheduled/event-driven retraining, MLflow registration, DVC/kubectl в image, candidate deploy/smoke, optional active promotion и полный baseline restore.
- Loki log-based alerts, сбор логов всех Docker containers и production webhook template для Alertmanager.
- Опционально: Istio canary/shadow, Flagger, пошаговый release и rollback.

## Быстрый старт в VS Code

### Требования

- Python 3.11 или 3.12, Git, VS Code.
- Для контейнерного запуска — Docker Desktop / Docker Engine с Compose.
- Рекомендуемые расширения уже перечислены в `.vscode/extensions.json`.

### Linux / macOS

```bash
cd credit-scoring-mlops
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements/dev.txt -r requirements/dvc.txt
pip install -e . --no-deps
cp .env.example .env
export PYTHONPATH=src
uvicorn credit_scoring.api.app:app --reload --port 8000
```

### Windows PowerShell

```powershell
cd credit-scoring-mlops
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements/dev.txt -r requirements/dvc.txt
pip install -e . --no-deps
Copy-Item .env.example .env
$env:PYTHONPATH = "src"
uvicorn credit_scoring.api.app:app --reload --port 8000
```

Откройте второй терминал:

```bash
python -m http.server 8081 --directory frontend
```

Проверка:

- рабочее место: `http://localhost:8081`;
- OpenAPI: `http://localhost:8000/docs`;
- readiness: `http://localhost:8000/health/ready`;
- метрики: `http://localhost:8000/metrics`.

В VS Code можно использовать **Run and Debug → FastAPI: debug**, задачи **Tests: pytest**, **ML: train + validate + benchmark + drift**, **Frontend: serve on 8081**. При запуске через Live Server на порту 5500 frontend автоматически обращается к API на порту 8000.

## Запуск в Docker

Минимальный пользовательский контур:

```bash
docker compose up --build -d backend frontend redis
```

Полный observability-контур:

```bash
cp .env.example .env
# при необходимости смените GRAFANA_ADMIN_PASSWORD в .env
docker compose up --build -d
```

| Сервис | URL |
|---|---|
| Frontend | http://localhost:8080 |
| API / OpenAPI | http://localhost:8000/docs |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| Alertmanager | http://localhost:9093 |
| MLflow | http://localhost:5000 |

Grafana локально: admin/admin, если пароль не изменен. Остановка: `docker compose down`. Данные named volumes сохраняются; полная очистка учебных volumes: `docker compose down -v`.

## Тестирование

```bash
export PYTHONPATH=src                    # Windows: $env:PYTHONPATH="src"
pytest
ruff check src scripts tests
python scripts/deploy/smoke_test.py --url http://localhost:8000
python scripts/load_testing/load_test.py --url http://localhost:8000 --requests 300 --concurrency 20
# Если задан API_KEY, добавьте к smoke/load командам: --api-key "$API_KEY"

# Реальные integration-проверки при установленных Docker и kind
bash scripts/monitoring/observability_acceptance.sh
bash scripts/deploy/kind_acceptance.sh
```

В проекте 35 автотестов: API contract, validation, batch, ONNX dynamic batch/output, deterministic A/B, immutable releases, Redis NetworkPolicy, container/CI dependency contracts, decision boundaries, synthetic data, YAML, DVC, Terraform structure, Airflow DAG syntax и frontend anchors. Дополнительно выполнены реальный Chromium-сценарий формы на desktop/mobile, полный DVC repro, Terraform validate, Kustomize/kubeconform, Hadolint, Trivy и штатные validators мониторинга. CI также запускает ephemeral Kubernetes rollout/authenticated smoke и live observability с фактической доставкой тестового алерта в отдельный webhook receiver; их evidence не подменяет Managed Cloud/production evidence. Реальный локальный Alertmanager→webhook test выполнен и сохранен в `reports/alert_webhook_test.json`.

## Воспроизведение ML-пайплайна

```bash
python scripts/model_training/generate_data.py
python scripts/model_training/train.py
python scripts/model_training/validate_onnx.py
python scripts/model_training/benchmark.py --device auto
python scripts/monitoring/drift_monitoring.py
```

Или одной командой: `dvc repro`. Граф: `dvc dag`. Runtime-кэши Python исключены через `.dvcignore`, поэтому запуск тестов или API не меняет dependency-хеш стадии обучения.

### Фактические результаты включенной модели

| Показатель | ONNX FP32 | ONNX INT8 |
|---|---:|---:|
| ROC AUC | 0,7199 | 0,7187 |
| F1 | 0,3764 | 0,3690 |
| Размер | 13,03 KiB | 9,09 KiB |
| Max abs logit difference от PyTorch | 4,77e-07 | 0,1009 |

INT8 уменьшает файл примерно на **30,3%**, но на маленькой сети не гарантирует ускорение. Поэтому FP32 — active, INT8 — candidate с A/B-контролем. Полные замеры: [docs/benchmark.md](docs/benchmark.md), [docs/load-test.md](docs/load-test.md), [reports/onnx_validation.json](reports/onnx_validation.json).

### DVC remote

Небольшие демонстрационные outputs намеренно хранятся с `cache: false`, чтобы проект работал сразу после clone. Для командной работы настройте Object Storage:

```bash
dvc remote add -d storage s3://<YOUR_UNIQUE_DVC_BUCKET>
dvc remote modify storage endpointurl https://storage.yandexcloud.net
export AWS_ACCESS_KEY_ID='<KEY_ID>'
export AWS_SECRET_ACCESS_KEY='<SECRET>'
dvc push
```

Для production рекомендуется убрать большие datasets/artifacts из Git, заменить `cache: false` на `cache: true` в `dvc.yaml`, выполнить `dvc repro && dvc push` и хранить в Git только указатели. В текущем self-contained demo `cache: false` намеренно оставляет outputs в Git и не обеспечивает их перенос через remote. Dockerfile поддерживает `DVC_PULL=true` для production-варианта с cached outputs; credentials не сохраняются в конечном образе.

## Airflow

```bash
docker compose -f docker-compose.yml -f docker-compose.airflow.yml up --build -d airflow
```

Airflow: `http://localhost:8081`, локально admin/admin. DAGs:

- `credit_scoring_retraining` — snapshot → data contract → train → ONNX validation → quality gate → MLflow registration → candidate deploy/smoke → DVC push → optional active promotion. Ошибка восстанавливает artifacts, registry и metrics.
- `credit_scoring_drift_monitor` — ежечасно: new data → раздельный Evidently → conditional TriggerDagRun → mark processed.

Airflow image устанавливает `apache-airflow==2.11.1` вместе с ML/DVC requirements и проверяется через `pip check`; конфликтующий global constraints-файл не используется. NumPy зафиксирован на совместимой с Evidently/OpenCV версии. CI дополнительно импортирует оба DAG через DagBag.

После retrain active остается на предыдущем immutable release, candidate указывает на новый. Если версия уже опубликована, повторное обучение с изменившимся артефактом останавливается и требует новый `MODEL_VERSION`, а не перезаписывает serving release. Локальный reload выполняется через `POST /api/v1/models/reload`; ключ передается через Nginx, а не JavaScript. Команды `promote_candidate.py`, `promote_active.py` и `rollback_model.py` покрывают весь lifecycle. Rollback также устанавливает `canary_percent: 0`; runtime перечитывает это значение из registry. Явный `CANARY_PERCENT` в env является override для отдельного deployment.

Для реального контура замените synthetic `prepare_data` на approved data snapshot и локальные учетные данные Airflow на секреты.

## Terraform и Kubernetes

Краткий путь:

```bash
cd infrastructure/bootstrap
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply

cd ../environments/staging
cp terraform.tfvars.example terraform.tfvars
terraform init && terraform plan && terraform apply

kubectl apply -k ../../deployment/kubernetes/overlays/staging
```

Обязательно замените примеры cloud/folder IDs, bucket names, `your-github-username`, DNS и секреты. Полная двухстадийная инструкция, remote state, monitoring и canary: [docs/deployment.md](docs/deployment.md).

## GitHub

### Первый push

```bash
git init
git add .
git commit -m "Complete credit scoring MLOps project"
git branch -M main
git remote add origin https://github.com/<YOUR_GITHUB_USERNAME>/credit-scoring-mlops.git
git push -u origin main
```

Не добавляйте `.env`, tfvars, kubeconfig и ключи — они исключены через `.gitignore`.

### Настройка CD

На первом push CI уже выполняет test/security/build. Для deploy добавьте в GitHub Environments:

- variables: `DEPLOY_ENABLED=true`, `STAGING_URL`, `PRODUCTION_URL`, `PROMETHEUS_URL`;
- secrets: `KUBECONFIG_STAGING`, `KUBECONFIG_PRODUCTION` в base64, `GHCR_READ_TOKEN`, `STAGING_API_KEY`, `PRODUCTION_API_KEY`;
- защиту production environment через required reviewers.

Пока `DEPLOY_ENABLED` не равен `true`, deploy-задачи пропускаются и отсутствие облачных секретов не ломает CI. Образы публикуются в GHCR с immutable Git SHA и `latest`.

## Структура

```text
credit-scoring-mlops/
├── .github/workflows/          # CI/CD и scheduled drift
├── .vscode/                    # Debug, tasks, extensions
├── airflow/dags/               # Scheduled + drift-triggered retraining
├── data/                       # Synthetic raw/reference/current/test
├── deployment/
│   ├── docker/                 # Multi-stage images
│   └── kubernetes/             # Base, overlays, Istio optional
├── docs/                       # Architecture, API, benchmarks, runbooks
├── frontend/                   # Nginx + autonomous HTML/CSS/JS
├── infrastructure/             # Terraform modules and environments
├── models/                     # PT/ONNX/INT8, metadata, registry
├── monitoring/                 # Prometheus, Grafana, Loki, alerts
├── reports/                    # Machine-readable validation/load reports
├── requirements/
├── scripts/                    # Training, monitoring, load, deploy
├── src/credit_scoring/         # Package, API, model runtime
├── tests/
├── docker-compose.yml
├── dvc.yaml / dvc.lock / params.yaml
└── Makefile
```

## Соответствие этапам задания

| Этап | Реализация и доказательства |
|---|---|
| 1. Подготовка модели | `train.py`, `validate_onnx.py`, `benchmark.py`, `docs/benchmark.md`, INT8 и качество до/после |
| 2. Cloud IaC | `infrastructure/modules/*`, staging/production, S3 remote state, CPU/GPU groups, SG |
| 3. Docker и K8s | `deployment/docker`, multi-stage + DVC, rolling, probes, ConfigMap/Secret, Ingress, HPA |
| 4. CI/CD | `.github/workflows/ci-cd.yml`, security, environments, canary scripts, SLO rollback |
| 5. Observability | `monitoring/`, Grafana dashboard, Loki, Alertmanager, `monitoring/RUNBOOK.md` |
| 6. Drift и модели | Evidently, concept/performance decay, registry/MLflow, A/B, optional shadow |
| 7. Автоматизация | Airflow DAGs, scheduled/data/drift triggers, quality gate, HPA, Redis |
| Документация | README, architecture, model card, API, deployment, monitoring, security, reports |

Подробный отчет для проверки: [PROJECT_REPORT.md](PROJECT_REPORT.md). Архитектура: [docs/architecture.md](docs/architecture.md). Model card: [docs/model-card.md](docs/model-card.md).

## Что проверено и что требует внешних ресурсов

Проверено локально: обучение, ONNX parity, INT8, полный и повторный DVC repro с persistent registry, 35 автотестов, линт, frontend build, authenticated API smoke и candidate→active→rollback lifecycle, 300 нагрузочных запросов с API key, desktop/mobile browser flow, Terraform validate для всех окружений и plan-time secret validation, Kustomize/kubeconform, Hadolint, Trivy filesystem scan, pip-audit и JSON Schema validation для Compose/GitHub Actions/Dependabot. Prometheus, Alertmanager, Loki и Promtail configs проверены их штатными валидаторами. В изолированном runtime выполнены Airflow `pip check`, DagBag import обоих DAG и 11 task tests от snapshot до candidate/DVC с baseline restore и smoke (`reports/airflow_task_test.json`). В CI дополнительно включены container runtime smoke и полный trainer image pipeline.

Требует ваших внешних ресурсов и поэтому не заявляется как выполненное развертывание: создание облачного кластера, managed GPU benchmark, реальный staging/production deploy, внешние alert notifications и работа Seldon Core. GPU-статус в benchmark указан честно — на текущем CPU-окружении он не измерялся.

## Внешняя приёмка 50/50

Для получения фактических внешних доказательств добавлены `benchmark_instance.py`, `cloud_acceptance.sh`, `verify_observability.py`, `collect_acceptance.py` и ручной workflow `.github/workflows/external-acceptance.yml`. Они проверяют cloud CPU/GPU, Terraform plan/apply, rollout, HPA, NetworkPolicy, live metrics/logs/alerts и внешнее уведомление. Полный статус формируется только после успешного выполнения всех проверок в GitHub Actions.

Инструкция: [docs/acceptance.md](docs/acceptance.md). Для повторного использования существующего Kubespray-кластера и registry из `AlexBuQA/netology-diplom` добавлен [отдельный deployment-профиль](docs/deployment.md#11-существующий-кластер-alexbuqanetology-diplom); его справочные данные не засчитываются как evidence нашей модели. Текущий честный статус без результатов нового развертывания: `reports/evidence/final_acceptance.json` — `pending_external_evidence`.
