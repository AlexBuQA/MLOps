#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements/dev.txt -r requirements/dvc.txt
pip install -e . --no-deps
cp -n .env.example .env || true
pytest
uvicorn credit_scoring.api.app:app --reload --port 8000
