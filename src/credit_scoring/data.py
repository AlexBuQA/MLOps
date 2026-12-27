"""Воспроизводимый генератор синтетических данных кредитного скоринга."""

import numpy as np
import pandas as pd

from credit_scoring.features import FEATURE_NAMES, TARGET


def generate_credit_data(
    n_samples: int = 6000, seed: int = 42, drift: bool = False
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    data = pd.DataFrame()
    data["age"] = np.clip(np.rint(rng.normal(39, 11, n_samples)), 18, 75)
    data["monthly_income"] = np.clip(rng.lognormal(11.15, 0.55, n_samples), 15000, 450000)
    data["employment_years"] = np.clip(np.rint(rng.gamma(2.2, 4.0, n_samples)), 0, data["age"] - 18)
    data["credit_amount"] = np.clip(rng.lognormal(13.0, 0.65, n_samples), 20000, 3500000)
    data["credit_term_months"] = rng.choice([6, 12, 18, 24, 36, 48, 60, 72, 84], n_samples)
    data["debt_to_income"] = np.clip(rng.beta(2.0, 4.2, n_samples) * 1.25, 0.01, 1.2)
    data["open_credit_accounts"] = np.clip(rng.poisson(2.4, n_samples), 0, 15)
    data["late_payments_12m"] = np.clip(rng.poisson(0.42, n_samples), 0, 12)
    data["credit_history_years"] = np.clip(rng.gamma(2.4, 3.4, n_samples), 0, data["age"] - 18)
    data["savings_balance"] = np.clip(rng.lognormal(10.4, 1.2, n_samples), 0, 2500000)
    data["dependents"] = np.clip(rng.poisson(0.85, n_samples), 0, 5)
    data["housing_owned"] = rng.binomial(1, 0.52, n_samples)

    if drift:
        # Одновременно меняем распределения и часть зависимости target от признаков.
        data["monthly_income"] *= 0.86
        data["credit_amount"] *= 1.18
        data["debt_to_income"] = np.clip(data["debt_to_income"] + 0.13, 0, 1.35)
        data["late_payments_12m"] = np.clip(
            data["late_payments_12m"] + rng.binomial(1, 0.16, n_samples), 0, 12
        )
        data["open_credit_accounts"] = np.clip(
            data["open_credit_accounts"] + rng.binomial(1, 0.12, n_samples), 0, 15
        )

    income = data["monthly_income"] / 100000
    amount = data["credit_amount"] / 500000
    savings = np.log1p(data["savings_balance"]) / 10
    history = data["credit_history_years"] / 10
    late_weight = 0.95 if not drift else 1.30
    dti_weight = 2.3 if not drift else 2.8
    logit = (
        -3.25
        + dti_weight * data["debt_to_income"]
        + late_weight * data["late_payments_12m"]
        + 0.24 * data["open_credit_accounts"]
        + 0.32 * amount
        + 0.018 * (data["credit_term_months"] - 24) / 12
        - 0.48 * income
        - 0.36 * savings
        - 0.15 * history
        - 0.32 * data["housing_owned"]
        + rng.normal(0, 0.45, n_samples)
    )
    if drift:
        # Новый экономический режим: накопления перестают быть защитным фактором.
        logit = logit + 1.60 * savings + 0.20 * amount
    probability = 1 / (1 + np.exp(-logit))
    data[TARGET] = rng.binomial(1, probability)
    if drift:
        # Часть правил принятия решения меняется: P(y|X) после смены режима отличается.
        flip = rng.random(n_samples) < 0.15
        data.loc[flip, TARGET] = 1 - data.loc[flip, TARGET]
    return data[FEATURE_NAMES + [TARGET]].round({column: 4 for column in FEATURE_NAMES})
