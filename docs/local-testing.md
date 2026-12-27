# Чек-лист локальной приемки

## Быстрый сценарий (10 минут)

1. Установите зависимости по README и запустите API на 8000.
2. Во втором терминале запустите frontend на 8081.
3. Откройте `http://localhost:8081`: статус должен быть «API доступен», ACTIVE MODEL — 1.1.0.
4. Нажмите «Низкий риск» → «Рассчитать риск». Проверьте вероятность, решение, модель и request ID.
5. Нажмите «Высокий риск» → «Рассчитать риск». В эталонном сценарии решение — «Отклонить».
6. Проверьте reset и разделы «Эксплуатация», «Архитектура».
7. Откройте `/docs`, выполните batch request на две заявки.
8. Выполните `pytest`, `ruff check src scripts tests`, `python scripts/deploy/smoke_test.py`.
9. Откройте `monitoring/reports/drift_report.html` и `reports/drift_summary.json`.
10. При Docker запустите полный Compose и проверьте Grafana dashboard и Loki logs.

## Полный ML-цикл

```bash
dvc repro
cat reports/onnx_validation.json
cat reports/drift_summary.json
python scripts/load_testing/load_test.py --requests 300 --concurrency 20
# Если включен API_KEY, добавьте --api-key "$API_KEY"
```

DVC требует Git repository (`git init`). Полный retrain использует только CPU по умолчанию. При изменении модели задайте новый `MODEL_VERSION`: существующий release не перезаписывается. Для GPU:

```bash
python scripts/model_training/benchmark.py --device gpu
```

Команда завершится с явной ошибкой, если CUDA или CUDAExecutionProvider недоступны; это ожидаемое поведение, а не пропущенный тест.

## Ожидаемые артефакты

- `models/metadata.json` — quality/artifact hashes/feature contract.
- `reports/onnx_validation.json` — `status: passed`.
- `docs/benchmark.md` — фактическая среда и замеры.
- `reports/drift_summary.json` — `drift_detected: true`, `retraining_recommended: true` на демонстрационном current.
- `monitoring/reports/drift_report.html` — Evidently UI.
- `reports/load_test.json` и `docs/load-test.md` — HTTP latency/RPS/decisions/variants.

## Частые проблемы

- **ModuleNotFoundError: credit_scoring** — выполните `pip install -e . --no-deps` или задайте `PYTHONPATH=src`.
- **CORS** — используйте порты 8080/8081/5500 или обновите `CORS_ORIGINS` в `.env`.
- **Model file not found** — не удаляйте `models/trained`; при необходимости выполните `python scripts/model_training/train.py`.
- **Порты заняты** — измените проброс в Compose или остановите прежний uvicorn/http.server.
- **DVC is not a git repository** — выполните `git init` в корне.
- **Airflow на 8081 конфликтует с frontend** — остановите standalone frontend или измените проброс Airflow.
