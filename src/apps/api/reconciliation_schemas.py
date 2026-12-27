"""Versioned financial-account and reconciliation schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from .models.models import (
    FinancialAccountType,
    ReconciliationSessionStatus,
    StatementImportStatus,
    StatementLineStatus,
)


class FinancialAccountCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    type: FinancialAccountType
    ledger_account_id: int
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    institution_name: str | None = Field(default=None, max_length=160)
    last_four: str | None = Field(default=None, min_length=4, max_length=4)


class FinancialAccountReadV1(BaseModel):
    id: int
    name: str
    type: FinancialAccountType
    ledger_account_id: int
    currency: str
    institution_name: str | None
    last_four: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class StatementLineInputV1(BaseModel):
    date: date
    description: str = Field(min_length=1, max_length=255)
    amount: Decimal
    external_ref: str | None = Field(default=None, max_length=255)


class StatementImportCreateV1(BaseModel):
    source_reference: str | None = Field(default=None, max_length=255)
    statement_start: date | None = None
    statement_end: date
    ending_balance: Decimal
    lines: list[StatementLineInputV1] = Field(min_length=1, max_length=10000)


class StatementLineReadV1(BaseModel):
    id: int
    date: date
    description: str
    amount: Decimal
    external_ref: str | None
    status: StatementLineStatus
    matched_transaction_id: int | None

    model_config = ConfigDict(from_attributes=True)


class StatementImportReadV1(BaseModel):
    id: int
    financial_account_id: int
    source_reference: str | None
    fingerprint: str
    statement_start: date | None
    statement_end: date
    ending_balance: Decimal
    status: StatementImportStatus
    lines: list[StatementLineReadV1] = Field(default_factory=list)


class StatementLineMatchV1(BaseModel):
    transaction_id: int | None = None
    counter_account_id: int | None = None
    ignore: bool = False


class ReconciliationReadV1(BaseModel):
    id: int
    financial_account_id: int
    statement_import_id: int
    statement_ending_balance: Decimal
    ledger_ending_balance: Decimal
    difference: Decimal
    status: ReconciliationSessionStatus
