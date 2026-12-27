"""Единый контракт признаков для обучения, API, интерфейса и drift-отчетов."""

FEATURE_NAMES = [
    "age",
    "monthly_income",
    "employment_years",
    "credit_amount",
    "credit_term_months",
    "debt_to_income",
    "open_credit_accounts",
    "late_payments_12m",
    "credit_history_years",
    "savings_balance",
    "dependents",
    "housing_owned",
]

TARGET = "default"
PREDICTION = "prediction"

EXAMPLE_APPLICATION = {
    "age": 35,
    "monthly_income": 95000.0,
    "employment_years": 8.0,
    "credit_amount": 650000.0,
    "credit_term_months": 36,
    "debt_to_income": 0.32,
    "open_credit_accounts": 3,
    "late_payments_12m": 0,
    "credit_history_years": 10.0,
    "savings_balance": 180000.0,
    "dependents": 1,
    "housing_owned": 1,
}

FEATURE_LABELS = {
    "age": "Возраст, лет",
    "monthly_income": "Доход в месяц, ₽",
    "employment_years": "Стаж, лет",
    "credit_amount": "Сумма кредита, ₽",
    "credit_term_months": "Срок, месяцев",
    "debt_to_income": "Платежи / доход",
    "open_credit_accounts": "Открытые кредиты",
    "late_payments_12m": "Просрочки за 12 мес.",
    "credit_history_years": "Кредитная история, лет",
    "savings_balance": "Накопления, ₽",
    "dependents": "Иждивенцы",
    "housing_owned": "Жилье в собственности",
}
