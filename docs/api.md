# API Credit Scoring

Base URL локально: `http://localhost:8000`. Интерактивная схема: `/docs`.

## Эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Readiness и загрузка модели |
| GET | `/metrics` | Prometheus metrics |
| GET | `/api/v1/models` | Версии, признаки и offline metrics |
| POST | `/api/v1/models/reload` | Verified reload registry/active/candidate |
| POST | `/api/v1/predict` | Скоринг одной заявки |
| POST | `/api/v1/predict/batch` | До 100 заявок в одном ONNX batch |
| GET | `/api/v1/drift/status` | Последний Evidently summary |

Если задан `API_KEY`, POST-запросы требуют заголовок `X-API-Key`. Для browser production-запросов Nginx подставляет ключ на серверной стороне; в JavaScript он отсутствует. Reload дополнительно проверяет SHA-256 и размер каждого ONNX-артефакта перед атомарной заменой sessions.

## Пример

```bash
curl -X POST http://localhost:8000/api/v1/predict \
  -H 'Content-Type: application/json' \
  -H 'X-Request-ID: demo-001' \
  -d '{
    "age": 35,
    "monthly_income": 95000,
    "employment_years": 8,
    "credit_amount": 650000,
    "credit_term_months": 36,
    "debt_to_income": 0.32,
    "open_credit_accounts": 3,
    "late_payments_12m": 0,
    "credit_history_years": 10,
    "savings_balance": 180000,
    "dependents": 1,
    "housing_owned": 1
  }'
```

Ответ содержит `default_probability`, `default_score`, `decision`, `risk_band`, `model_version`, `variant`, `inference_ms`, `cached` и `request_id`. Variant выбирается детерминированно по SHA-256 сериализованных признаков заявки: повтор той же заявки с другим request ID не меняет модель. Процент candidate-трафика читается из `models/registry.json`; явный `CANARY_PERCENT` в окружении имеет приоритет как deployment override.

## Ошибки

- `401` — неверный/отсутствующий API key, если он включен.
- `422` — диапазон признака, неизвестное поле или несогласованные стаж/история.
- `500` — внутренняя ошибка; ищите `X-Request-ID` в structured logs.

Batch-запрос: `{"applications": [{...}, {...}]}`; максимум 100 элемента. Для больших выгрузок используйте отдельный offline-процесс, а не публичный synchronous API.
