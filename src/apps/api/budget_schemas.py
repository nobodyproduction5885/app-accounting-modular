"""Product-facing budget schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class BudgetCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    start_date: date
    end_date: date
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class BudgetReadV1(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    currency: str

    model_config = ConfigDict(from_attributes=True)


class BudgetLineInputV1(BaseModel):
    account_id: int
    period_start: date
    amount: Decimal


class BudgetLineReadV1(BaseModel):
    id: int
    account_id: int
    account_code: str | None
    account_name: str
    period_start: date
    amount: Decimal


class BudgetDetailV1(BudgetReadV1):
    lines: list[BudgetLineReadV1] = Field(default_factory=list)


class BudgetReportLineV1(BaseModel):
    account_id: int
    account_code: str | None
    account_name: str
    period_start: date
    budget_amount: Decimal
    actual_amount: Decimal
    variance: Decimal


class BudgetReportV1(BaseModel):
    budget_id: int
    currency: str
    total_budget: Decimal
    total_actual: Decimal
    total_variance: Decimal
    lines: list[BudgetReportLineV1]
