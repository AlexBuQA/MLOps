"""Locust: locust -f scripts/load_testing/locustfile.py --host http://localhost:8000"""

import random

from locust import HttpUser, between, task


class CreditScoringUser(HttpUser):
    wait_time = between(0.05, 0.20)

    @task
    def predict(self):
        payload = {
            "age": random.randint(22, 60),
            "monthly_income": random.randrange(25000, 250000, 1000),
            "employment_years": 5,
            "credit_amount": random.randrange(50000, 2000000, 10000),
            "credit_term_months": 36,
            "debt_to_income": round(random.uniform(0.05, 1.0), 3),
            "open_credit_accounts": 3,
            "late_payments_12m": random.randrange(0, 4),
            "credit_history_years": 5,
            "savings_balance": 100000,
            "dependents": 1,
            "housing_owned": 1,
        }
        self.client.post("/api/v1/predict", json=payload)
