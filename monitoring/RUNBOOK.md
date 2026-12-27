# Runbook: реагирование на инциденты Credit Scoring

## Общий порядок

1. Зафиксируйте время инцидента, `alertname`, environment и `request_id` из логов.
2. Проверьте `/health/ready`, Grafana и последний успешный CI/CD-run.
3. Ограничьте влияние: откатите Deployment или переведите весь трафик на active-модель.
4. Не меняйте одновременно модель, preprocessing и инфраструктуру — это затрудняет анализ причины.
5. После восстановления добавьте timeline, причину и corrective actions в протокол инцидента.

## API недоступен

**Алерт:** `CreditScoringApiDown`.

```bash
kubectl get pods -n credit-scoring -l app=credit-scoring-api
kubectl describe deployment/credit-scoring-api -n credit-scoring
kubectl logs deployment/credit-scoring-api -n credit-scoring --tail=200
```

Проверьте наличие `model.onnx`, `model.quant.onnx` и `metadata.json`, лимиты памяти, Secret/ConfigMap и readiness probe. При связи с релизом:

```bash
bash scripts/deploy/rollback.sh credit-scoring credit-scoring-api
```

## Рост 5xx

Проверьте распределение ошибок по `request_id`, валидность входного JSON и доступность ONNX Runtime. Redis не должен быть причиной отказа: кэш работает fail-open. Если ошибки начались после релиза, откатите Deployment; если после смены модели, установите `CANARY_PERCENT=0`.

## Высокая latency

1. Сравните p50/p95/p99 HTTP и ONNX inference.
2. Проверьте CPU throttling, количество реплик и HPA.
3. Убедитесь, что `ORT_INTRA_THREADS` не создает oversubscription: для pod с 2 CPU начните с 2.
4. Временно отключите candidate (`CANARY_PERCENT=0`) и сравните latency.
5. Повторите benchmark на том же типе инстанса. Не масштабируйте GPU без подтвержденного узкого места.

## Data drift / performance decay

```bash
python scripts/monitoring/drift_monitoring.py
cat reports/drift_summary.json
```

- Проверьте источник current data, схему, единицы измерения и поздно поступающие target.
- При `data_drift_detected=true` запустите DAG `credit_scoring_retraining` после data-quality проверки.
- При `concept_drift_detected=true` не промоутируйте модель автоматически без сравнения ROC AUC/PR AUC на holdout и согласования порога решения.
- Candidate с худшим качеством не должен получать production-трафик.

## Аномальная доля отказов

Сверьте долю отказов по active/candidate, распределения `debt_to_income`, `late_payments_12m` и `default_probability`. Проверьте, не изменился ли клиентский канал. При корректных данных решение об изменении порога принимается владельцем риск-политики, а не только DS-командой.

## Откат канареечного релиза

```bash
kubectl patch virtualservice credit-scoring -n credit-scoring --type=json \
  -p='[{"op":"replace","path":"/spec/http/0/route/1/weight","value":0}]'
kubectl scale deployment/credit-scoring-api-candidate -n credit-scoring --replicas=0
```

Затем проверьте `error rate`, p95 и `credit_scoring_predictions_total{variant="active"}` в течение минимум 15 минут.
