"""Standard financial statements derived from posted ledger truth."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import cast

from sqlmodel import Session

from ..models.models import AccountType, Organization
from .ledger_service import LedgerService, TrialBalanceRow


@dataclass(slots=True, frozen=True)
class StatementLine:
    account_id: int
    account_code: str | None
    account_name: str
    account_type: AccountType
    amount: Decimal


@dataclass(slots=True, frozen=True)
class IncomeStatement:
    start_date: date | None
    end_date: date | None
    currency: str
    revenue: tuple[StatementLine, ...]
    expenses: tuple[StatementLine, ...]
    total_revenue: Decimal
    total_expenses: Decimal
    net_income: Decimal


@dataclass(slots=True, frozen=True)
class BalanceSheet:
    as_of: date | None
    currency: str
    assets: tuple[StatementLine, ...]
    liabilities: tuple[StatementLine, ...]
    equity: tuple[StatementLine, ...]
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    current_earnings: Decimal
    equation_difference: Decimal


class FinancialStatementService:
    """Build profile-neutral statements from the shared double-entry ledger."""

    def __init__(self, session: Session, organization: Organization):
        if organization.id is None:
            raise ValueError("workspace missing identifier")
        self.organization = organization
        self.ledger = LedgerService(session, organization_id=organization.id)

    def _rows(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[TrialBalanceRow]:
        result = self.ledger.trial_balance(
            start_date=start_date,
            end_date=end_date,
            currency=self.organization.base_currency,
        )
        return cast(list[TrialBalanceRow], result["rows"])

    @staticmethod
    def _line(row: TrialBalanceRow, amount: Decimal) -> StatementLine:
        return StatementLine(
            account_id=row.account_id,
            account_code=row.account_code,
            account_name=row.account_name,
            account_type=row.account_type,
            amount=amount,
        )

    def income_statement(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> IncomeStatement:
        rows = self._rows(start_date=start_date, end_date=end_date)
        revenue = tuple(self._line(row, -row.balance) for row in rows if row.account_type == AccountType.REVENUE)
        expenses = tuple(self._line(row, row.balance) for row in rows if row.account_type == AccountType.EXPENSE)
        total_revenue = sum((line.amount for line in revenue), start=Decimal("0"))
        total_expenses = sum((line.amount for line in expenses), start=Decimal("0"))
        return IncomeStatement(
            start_date=start_date,
            end_date=end_date,
            currency=self.organization.base_currency,
            revenue=revenue,
            expenses=expenses,
            total_revenue=total_revenue,
            total_expenses=total_expenses,
            net_income=total_revenue - total_expenses,
        )

    def balance_sheet(self, *, as_of: date | None = None) -> BalanceSheet:
        rows = self._rows(end_date=as_of)
        assets = tuple(self._line(row, row.balance) for row in rows if row.account_type == AccountType.ASSET)
        liabilities = tuple(self._line(row, -row.balance) for row in rows if row.account_type == AccountType.LIABILITY)
        equity = tuple(self._line(row, -row.balance) for row in rows if row.account_type == AccountType.EQUITY)
        total_assets = sum((line.amount for line in assets), start=Decimal("0"))
        total_liabilities = sum((line.amount for line in liabilities), start=Decimal("0"))
        total_equity = sum((line.amount for line in equity), start=Decimal("0"))
        earnings = self.income_statement(end_date=as_of).net_income
        difference = total_assets - (total_liabilities + total_equity + earnings)
        return BalanceSheet(
            as_of=as_of,
            currency=self.organization.base_currency,
            assets=assets,
            liabilities=liabilities,
            equity=equity,
            total_assets=total_assets,
            total_liabilities=total_liabilities,
            total_equity=total_equity,
            current_earnings=earnings,
            equation_difference=difference,
        )
