$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python -m venv .venv
& .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements/dev.txt -r requirements/dvc.txt
pip install -e . --no-deps
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$env:PYTHONPATH = "src"
pytest
uvicorn credit_scoring.api.app:app --reload --port 8000
