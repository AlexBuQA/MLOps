#!/usr/bin/env python3
"""Генерация воспроизводимого набора данных без внешних загрузок."""

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from credit_scoring.data import generate_credit_data  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "data/raw/credit_applications.csv")
    args = parser.parse_args()
    params = yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))
    data = generate_credit_data(params["data"]["n_samples"], params["seed"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(args.output, index=False)
    print(f"Сохранено {len(data)} строк: {args.output}")
    print(f"Доля дефолтов: {data['default'].mean():.4f}")


if __name__ == "__main__":
    main()
