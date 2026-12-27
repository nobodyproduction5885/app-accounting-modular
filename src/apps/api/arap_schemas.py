"""Product-facing accounts-receivable/payable schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from .models.models import (
    BusinessDocumentStatus,
    BusinessDocumentType,
    ContactRole,
)


class ArApSettingsUpdateV1(BaseModel):
    receivable_account_id: int | None = None
    payable_account_id: int | None = None
    default_cash_account_id: int | None = None


class ArApSettingsReadV1(BaseModel):
    organization_id: int
    receivable_account_id: int | None
    payable_account_id: int | None
    default_cash_account_id: int | None

    model_config = ConfigDict(from_attributes=True)


class ContactCreateV1(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    role: ContactRole = ContactRole.BOTH
    email: str | None = Field(default=None, max_length=320)


class ContactReadV1(BaseModel):
    id: int
    name: str
    role: ContactRole
    email: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class BusinessDocumentLineInputV1(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    unit_amount: Decimal = Field(ge=0)
    account_id: int


class BusinessDocumentCreateV1(BaseModel):
    document_type: BusinessDocumentType
    document_number: str = Field(min_length=1, max_length=80)
    contact_id: int
    issue_date: date
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    lines: list[BusinessDocumentLineInputV1] = Field(min_length=1, max_length=500)


class BusinessDocumentLineReadV1(BaseModel):
    id: int
    description: str
    quantity: Decimal
    unit_amount: Decimal
    account_id: int
    line_total: Decimal

    model_config = ConfigDict(from_attributes=True)


class BusinessDocumentPaymentReadV1(BaseModel):
    id: int
    transaction_id: int
    amount: Decimal
    source_reference: str
    applied_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BusinessDocumentReadV1(BaseModel):
    id: int
    document_type: BusinessDocumentType
    document_number: str
    contact_id: int
    contact_name: str
    issue_date: date
    due_date: date | None
    currency: str
    status: BusinessDocumentStatus
    subtotal: Decimal
    balance_due: Decimal
    posted_transaction_id: int | None
    lines: list[BusinessDocumentLineReadV1] = Field(default_factory=list)
    payments: list[BusinessDocumentPaymentReadV1] = Field(default_factory=list)


class BusinessDocumentPaymentApplyV1(BaseModel):
    date: date
    amount: Decimal = Field(gt=0)
    source_reference: str = Field(min_length=1, max_length=255)
    cash_account_id: int | None = None


class BusinessDocumentVoidV1(BaseModel):
    date: date


class AgingItemV1(BaseModel):
    document_id: int
    document_number: str
    contact_id: int
    contact_name: str
    due_date: date | None
    balance_due: Decimal
    days_overdue: int
    bucket: str


class AgingReportV1(BaseModel):
    document_type: BusinessDocumentType
    as_of: date
    currency: str
    total_due: Decimal
    current: Decimal
    days_1_30: Decimal
    days_31_60: Decimal
    days_61_90: Decimal
    days_91_plus: Decimal
    items: list[AgingItemV1]
