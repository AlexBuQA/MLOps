"""Pydantic-контракты API с доменной валидацией."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class CreditApplication(BaseModel):
    model_config = {"extra": "forbid"}

    age: int = Field(ge=18, le=75, description="Возраст заемщика")
    monthly_income: float = Field(ge=15000, le=10_000_000, description="Доход в месяц, руб.")
    employment_years: float = Field(ge=0, le=60)
    credit_amount: float = Field(ge=1000, le=50_000_000)
    credit_term_months: int = Field(ge=1, le=360)
    debt_to_income: float = Field(ge=0, le=5, description="Доля платежей по долгам в доходе")
    open_credit_accounts: int = Field(ge=0, le=50)
    late_payments_12m: int = Field(ge=0, le=100)
    credit_history_years: float = Field(ge=0, le=60)
    savings_balance: float = Field(ge=0, le=1_000_000_000)
    dependents: int = Field(ge=0, le=10)
    housing_owned: int = Field(ge=0, le=1)

    @model_validator(mode="after")
    def validate_history(self):
        possible_years = self.age - 18
        if self.employment_years > possible_years:
            raise ValueError("employment_years не может превышать возраст минус 18 лет")
        if self.credit_history_years > possible_years:
            raise ValueError("credit_history_years не может превышать возраст минус 18 лет")
        return self


class BatchApplicationRequest(BaseModel):
    applications: list[CreditApplication] = Field(min_length=1, max_length=100)


class PredictionResponse(BaseModel):
    request_id: str
    default_probability: float
    default_score: int
    decision: Literal["approve", "manual_review", "reject"]
    risk_band: Literal["low", "medium", "high"]
    threshold: float
    model_version: str
    variant: Literal["active", "candidate"]
    inference_ms: float
    cached: bool


class BatchPredictionResponse(BaseModel):
    predictions: list[PredictionResponse]
    count: int


class ModelInfoResponse(BaseModel):
    name: str
    version: str
    candidate_version: str
    format: str
    feature_names: list[str]
    threshold: float
    metrics: dict
    canary_percent: int


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    model_loaded: bool = False
