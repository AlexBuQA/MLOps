PYTHON ?= python
PIP ?= pip
export PYTHONPATH := src

.PHONY: setup data train validate benchmark drift test lint run frontend smoke load-test compose-up compose-down airflow-up integration-kubernetes integration-observability terraform-check clean

setup:
	$(PIP) install -r requirements/dev.txt -r requirements/dvc.txt
	$(PIP) install -e . --no-deps

data:
	$(PYTHON) scripts/model_training/generate_data.py

train:
	$(PYTHON) scripts/model_training/train.py

validate:
	$(PYTHON) scripts/model_training/validate_onnx.py

benchmark:
	$(PYTHON) scripts/model_training/benchmark.py --device auto

drift:
	$(PYTHON) scripts/monitoring/drift_monitoring.py

test:
	pytest

lint:
	ruff check src scripts tests

run:
	uvicorn credit_scoring.api.app:app --reload --host 0.0.0.0 --port 8000

frontend:
	cd frontend && $(PYTHON) -m http.server 8081

smoke:
	$(PYTHON) scripts/deploy/smoke_test.py --url http://localhost:8000

load-test:
	$(PYTHON) scripts/load_testing/load_test.py --url http://localhost:8000 --requests 300 --concurrency 20

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

airflow-up:
	docker compose -f docker-compose.yml -f docker-compose.airflow.yml up --build -d airflow

integration-kubernetes:
	bash scripts/deploy/kind_acceptance.sh

integration-observability:
	bash scripts/monitoring/observability_acceptance.sh

terraform-check:
	terraform fmt -check -recursive infrastructure

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov frontend/dist
