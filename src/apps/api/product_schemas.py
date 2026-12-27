"""Versioned product-facing API schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .models.models import AccountType, WorkspaceProfile
from .schemas import Posting


class WorkspaceCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    profile: WorkspaceProfile = WorkspaceProfile.BUSINESS
    base_currency: str = Field(default="USD", min_length=3, max_length=3)
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    locale: str = Field(default="en-US", min_length=1, max_length=32)
    create_starter_accounts: bool = True


class WorkspaceSummaryV1(BaseModel):
    id: int
    name: str
    profile: WorkspaceProfile
    base_currency: str
    fiscal_year_start_month: int
    timezone: str
    locale: str

    model_config = ConfigDict(from_attributes=True)


class AccountCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    type: AccountType
    code: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class AccountReadV1(BaseModel):
    id: int
    name: str
    type: AccountType
    code: str | None
    currency: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class TransactionCreateV1(BaseModel):
    date: date
    description: str = Field(min_length=1, max_length=255)
    postings: list[Posting] = Field(min_length=2, max_length=500)
    source_reference: str | None = Field(default=None, max_length=255)


class TransactionPostingV1(BaseModel):
    account_id: int
    account_code: str | None
    account_name: str
    debit: Decimal
    credit: Decimal
    currency: str


class TransactionReadV1(BaseModel):
    id: int
    date: date
    description: str
    source_reference: str | None
    postings: list[TransactionPostingV1]


class StatementLineV1(BaseModel):
    account_id: int
    account_code: str | None
    account_name: str
    account_type: AccountType
    amount: Decimal


class IncomeStatementV1(BaseModel):
    statement: Literal["income_statement"] = "income_statement"
    start_date: date | None
    end_date: date | None
    currency: str
    revenue: list[StatementLineV1]
    expenses: list[StatementLineV1]
    total_revenue: Decimal
    total_expenses: Decimal
    net_income: Decimal


class BalanceSheetV1(BaseModel):
    statement: Literal["balance_sheet"] = "balance_sheet"
    as_of: date | None
    currency: str
    assets: list[StatementLineV1]
    liabilities: list[StatementLineV1]
    equity: list[StatementLineV1]
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    current_earnings: Decimal
    equation_difference: Decimal


class BootstrapOwnerV1(BaseModel):
    """One-time local owner/workspace bootstrap for an empty database."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=4096)
    name: str | None = Field(default=None, max_length=255)
    workspace: WorkspaceCreateV1


class BootstrapResultV1(BaseModel):
    user_id: int
    email: str
    workspace: WorkspaceSummaryV1


class AccountUpdateV1(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    code: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class TrialBalanceLineV1(BaseModel):
    account_id: int
    account_code: str | None
    account_name: str
    account_type: AccountType
    currency: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


class TrialBalanceV1(BaseModel):
    rows: list[TrialBalanceLineV1]
    total_debit: Decimal
    total_credit: Decimal


class GeneralLedgerLineV1(BaseModel):
    transaction_id: int
    date: date
    description: str
    source_reference: str | None
    account_id: int
    account_code: str | None
    account_name: str
    debit: Decimal
    credit: Decimal
    currency: str


class CashActivityLineV1(BaseModel):
    period: str
    net_change: Decimal


class CashActivityV1(BaseModel):
    currency: str
    current_cash: Decimal
    activity: list[CashActivityLineV1]


class TransactionImportRowV1(BaseModel):
    row_number: int
    date: date
    description: str
    account_code: str
    account_name: str | None = None
    account_type: AccountType | None = None
    currency: str | None = None
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    source_reference: str | None = None


class TransactionImportPreviewRequestV1(BaseModel):
    csv_text: str = Field(min_length=1, max_length=5_000_000)


class TransactionImportPreviewV1(BaseModel):
    rows: list[TransactionImportRowV1]
    transaction_count: int
    account_codes: list[str]
    errors: list[str] = Field(default_factory=list)


class TransactionImportCommitV1(BaseModel):
    rows: list[TransactionImportRowV1] = Field(min_length=1, max_length=10000)
    source: str = Field(default="csv-import", min_length=1, max_length=64)
