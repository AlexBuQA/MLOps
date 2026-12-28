# Развертывание в Yandex Cloud и Kubernetes

## 1. Подготовка

Нужны Terraform ≥1.9, YC CLI, kubectl, права на VPC, Managed Kubernetes, service accounts, KMS и Object Storage. Замените `credit-scoring-terraform-state-change-me` и `credit-scoring-change-me` на уникальные имена.

```bash
export TF_VAR_yc_token='<YC_IAM_TOKEN>'
export TF_VAR_cloud_id='<CLOUD_ID>'
export TF_VAR_folder_id='<FOLDER_ID>'
export AWS_ACCESS_KEY_ID='<S3_STATIC_KEY_ID>'
export AWS_SECRET_ACCESS_KEY='<S3_STATIC_SECRET>'
```

В tfvars обязательно задайте `api_allowed_cidrs` с вашим внешним IP `/32` или CIDR корпоративного VPN. Значение `0.0.0.0/0` для Kubernetes API в production не используется. Security group также содержит `loadbalancer_healthchecks`, internal/self rules, pod/service CIDRs и ICMP только из administrator CIDRs.

## 2. Bootstrap remote state

```bash
cd infrastructure/bootstrap
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply
```

Синхронизируйте bucket в `infrastructure/environments/*/versions.tf`. Bootstrap выполняется один раз с локальным state; staging и production используют независимые S3 keys.

## 3. Создание инфраструктуры

```bash
cd ../environments/staging
cp terraform.tfvars.example terraform.tfvars
# заполните IDs, unique bucket_prefix и api_allowed_cidrs
terraform init
terraform plan
terraform apply
```

Production аналогично. Для учебного production CPU node group ограничена 3–4 нодами по 4 vCPU / 8 GiB / 64 GiB `network-ssd`; этого достаточно для трех исходных backend-подов и HPA до десяти подов без резервирования десяти VM. KMS key выдается через `yandex_kms_symmetric_key_iam_binding` ровно cluster service account с ролью `kms.keys.encrypterDecrypter`; зависимость включена в cluster creation. GPU включается отдельно через `gpu_enabled=true` при наличии квоты. Для актуального Yandex provider подсеть node groups задается только через `instance_template.network_interface.subnet_ids`: устаревший `allocation_policy.location.subnet_id` несовместим с этой конфигурацией и не используется. Зона node groups отделена от master через `node_group_zone`: для staging используется `ru-central1-d`, поскольку в `ru-central1-a` исчерпана квота `network-ssd`; это не требует пересоздания master. После подтверждения исчерпания той же квоты в `ru-central1-d` загрузочный диск CPU-нод staging переведен на `network-hdd` через `cpu_disk_type`; модуль по умолчанию сохраняет `network-ssd` для production, а GPU-диск не изменяется.

## 4. Monitoring

```bash
yc managed-kubernetes cluster get-credentials credit-scoring-staging --external
```

Установите `enable_monitoring=true`, передайте `TF_VAR_grafana_admin_password` через защищенную переменную и повторите apply. Helm ставит kube-prometheus-stack, Loki с log-based ruler alerts и Promtail. Для SingleBinary Loki правила создаются через ConfigMap с меткой `loki_rule`, который обнаруживает штатный sidecar: поле `loki.rulerConfig.rules` не поддерживается Loki. В небольшом staging отключены `chunksCache`, `resultsCache` и `lokiCanary`, а ресурсы SingleBinary и sidecar ограничены явно. Зависящий от canary Helm test также отключен через `test.enabled=false`; фактическая проверка Loki выполняется отдельно через Promtail и LogQL. Для внешних уведомлений передайте HTTPS URL через sensitive-переменную `TF_VAR_alert_webhook_url`; без нее используется стандартная конфигурация Alertmanager. URL не записывается в tfvars, Git или evidence: отчет подтверждает только факт получения тестового alert отдельным receiver. В receivers сохраняется стандартный `null`, необходимый маршруту `Watchdog`; его удаление приводит к `undefined receiver "null" used in route` и останавливает reconcile operator. Имя исходного Secret задается явно через `alertmanagerSpec.configSecret`.

## 5. Секреты и приложение

Сначала примените overlay, затем создайте registry/API secrets и только после этого обновляйте images — этот же порядок использует CI.

```bash
kubectl apply -k deployment/kubernetes/overlays/staging

kubectl -n credit-scoring-staging create secret docker-registry ghcr-pull-secret \
  --docker-server=ghcr.io --docker-username='<GITHUB_USERNAME>' \
  --docker-password='<GHCR_READ_TOKEN>' --dry-run=client -o yaml | kubectl apply -f -

kubectl -n credit-scoring-staging create secret generic credit-scoring-secrets \
  --from-literal=API_KEY='<STRONG_RANDOM_KEY>' --dry-run=client -o yaml | kubectl apply -f -
```

В `deployment/kubernetes/base/kustomization.yaml` и `optional/istio/candidate.yaml` замените `your-github-username`. Для приватных GHCR images `GHCR_READ_TOKEN` должен иметь `read:packages`.

### API_KEY и frontend

Ключ не встраивается в JavaScript и не передается пользователю. Frontend получает его из Kubernetes Secret, а Nginx envsubst подставляет `X-API-Key` только при proxying к `credit-scoring-api`. Browser → Nginx идет без ключа; Nginx → FastAPI — с ключом. Direct API clients и CI используют тот же ключ через `--api-key`.

```bash
kubectl -n credit-scoring-staging rollout status deployment/credit-scoring-api
kubectl -n credit-scoring-staging rollout status deployment/credit-scoring-frontend
```

Для production нужны metrics-server, Ingress NGINX, Calico, Prometheus CRDs и TLS secret `credit-scoring-tls`.

Для реальной проверки манифестов в ephemeral kind-кластере при установленных Docker, kind и kubectl:

```bash
bash scripts/deploy/kind_acceptance.sh
```

Скрипт собирает и загружает образы в кластер, применяет полный staging overlay, дожидается rollout Redis/backend/frontend, проверяет HPA, Redis NetworkPolicy и authenticated smoke. Evidence сохраняется как `kubernetes-kind.json` с `managed_kubernetes=false`; это integration test, а не замена облачного Managed Kubernetes. В CI выполняется job `integration-kubernetes`.

## 6. Model lifecycle

Каждый retrain создает immutable `models/releases/<version>/model*`. Registry хранит independent active/candidate и `previous_active`. Для нового обучения задавайте уникальный `MODEL_VERSION`: при совпадении версии и изменении artifact hash обучение завершится ошибкой до замены serving release. Runtime берет `canary_percent` из registry после reload; `CANARY_PERCENT` в ConfigMap/env используется как явный override, например `100` для выделенного candidate Deployment. Model-level rollback устанавливает candidate traffic в 0, а Deployment rollback выполняется отдельно через `rollback.sh`.

```bash
# Candidate + reload + authenticated smoke
python scripts/deploy/promote_candidate.py --url https://<HOST> --api-key "$API_KEY"

# Только после canary/SLO approval
python scripts/deploy/promote_active.py --confirm-active --url https://<HOST> --api-key "$API_KEY"

# Model-level rollback
python scripts/deploy/rollback_model.py --url https://<HOST> --api-key "$API_KEY"
```

Для Kubernetes candidate-образа:

```bash
python scripts/deploy/promote_candidate.py \
  --kubernetes-namespace credit-scoring-production \
  --candidate-image ghcr.io/<OWNER>/credit-scoring-backend:<IMMUTABLE_SHA> \
  --url https://<HOST> --api-key "$API_KEY"
```

## 7. Canary / shadow / rollback

```bash
kubectl apply -f deployment/kubernetes/optional/istio/candidate.yaml
kubectl apply -f deployment/kubernetes/optional/istio/canary.yaml
bash scripts/deploy/canary_release.sh credit-scoring http://<INGRESS_IP>
```

`shadow.yaml` применяется вместо canary. Для staging/production замените namespace в optional manifests на соответствующий. Deployment rollback:

```bash
bash scripts/deploy/rollback.sh credit-scoring-production credit-scoring-api
```

## 8. GitHub Environments

Variables: `DEPLOY_ENABLED=true`, `STAGING_URL`, `PRODUCTION_URL`, `PROMETHEUS_URL`.

Secrets:

- `KUBECONFIG_STAGING`, `KUBECONFIG_PRODUCTION` в base64;
- `GHCR_READ_TOKEN`;
- `STAGING_API_KEY`, `PRODUCTION_API_KEY`.

Production требует непустые API key и GHCR token. CI нормализует registry namespace в lowercase, создает secrets до rollout, передает ключ в smoke/post-deploy monitor и запускает rollback через `bash`, поэтому executable bit не требуется.

## 9. Alertmanager production webhook

```bash
export ALERT_WEBHOOK_URL='https://<CORPORATE_ALERT_GATEWAY>/<SECRET_PATH>'
python scripts/monitoring/render_alertmanager.py
```

Скопируйте `monitoring/alertmanager/alertmanager.rendered.yml` в защищенное хранилище/Secret. Файл исключен из Git; шаблон содержит только `${ALERT_WEBHOOK_URL}`.

## 10. Фактическая внешняя приёмка

Для повторяемых Terraform plan/apply, rollout/HPA/NetworkPolicy checks и сохранения evidence используйте `bash scripts/deploy/cloud_acceptance.sh <environment>`. Apply требует одновременно `APPLY=true` и `CONFIRM_APPLY=YES`. Полный cloud/GPU/observability-контур и ручной GitHub workflow описаны в [acceptance.md](acceptance.md).

## 11. Существующий кластер `AlexBuQA/netology-diplom`

Публичный репозиторий [AlexBuQA/netology-diplom](https://github.com/AlexBuQA/netology-diplom) описывает реально подготовленную среду Yandex Cloud: VPC, self-managed Kubernetes из трех ВМ через Kubespray, `kube-prometheus-stack`, Ingress NGINX и Container Registry. Это другой проект с тестовым Nginx-приложением, поэтому его скриншоты и результаты не подтверждают развертывание credit-scoring API, наши Terraform modules или model benchmarks.

Существующую среду можно повторно использовать как **deployment target**. В README источника указан существующий registry `cr.yandex/crpfdk2dgogep9irkq8g`; перед использованием проверьте его доступность и свои права push. Нужны локальный kubeconfig этого кластера и секреты registry/API, которые не хранятся в публичном репозитории.

Пример staging-развертывания нашей системы:

```bash
export KUBECONFIG='<PATH_TO_EXISTING_CLUSTER_KUBECONFIG>'
export REGISTRY='cr.yandex/crpfdk2dgogep9irkq8g'
export IMAGE_TAG='<IMMUTABLE_GIT_SHA>'
export API_KEY_VALUE='<STAGING_API_KEY>'

kubectl get nodes

docker build -f deployment/docker/Dockerfile.backend -t "$REGISTRY/credit-scoring-backend:$IMAGE_TAG" .
docker build -f deployment/docker/Dockerfile.frontend -t "$REGISTRY/credit-scoring-frontend:$IMAGE_TAG" .
docker push "$REGISTRY/credit-scoring-backend:$IMAGE_TAG"
docker push "$REGISTRY/credit-scoring-frontend:$IMAGE_TAG"

kubectl apply -k deployment/kubernetes/overlays/staging
kubectl -n credit-scoring-staging create secret docker-registry ghcr-pull-secret \
  --docker-server=cr.yandex --docker-username='<YCR_USERNAME>' \
  --docker-password='<YCR_PASSWORD>' --dry-run=client -o yaml | kubectl apply -f -
kubectl -n credit-scoring-staging create secret generic credit-scoring-secrets \
  --from-literal=API_KEY="$API_KEY_VALUE" --dry-run=client -o yaml | kubectl apply -f -

kubectl -n credit-scoring-staging set image deployment/credit-scoring-api \
  api="$REGISTRY/credit-scoring-backend:$IMAGE_TAG"
kubectl -n credit-scoring-staging set image deployment/credit-scoring-frontend \
  frontend="$REGISTRY/credit-scoring-frontend:$IMAGE_TAG"
kubectl -n credit-scoring-staging rollout status deployment/credit-scoring-api --timeout=300s
kubectl -n credit-scoring-staging rollout status deployment/credit-scoring-frontend --timeout=300s

python scripts/deploy/smoke_test.py --url 'http://<EXISTING_INGRESS_URL>' --api-key "$API_KEY_VALUE"
```

Имя `ghcr-pull-secret` сохранено для совместимости с манифестами, хотя `--docker-server` указывает на Yandex Container Registry. Для production отдельно настройте production namespace, DNS, TLS и secrets.

Успешный rollout в этом кластере будет новым фактическим evidence нашей системы, но останется `self-managed`, а не Yandex Managed Kubernetes. Он не отмечает автоматически Terraform plan/apply наших модулей, cloud CPU/GPU benchmarks или production observability в `final_acceptance.json`.
