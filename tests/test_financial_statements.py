from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.api.models.models import Organization, WorkspaceProfile
from apps.api.services.financial_statement_service import FinancialStatementService
from apps.api.services.ledger_service import LedgerService
from sqlmodel import Session, SQLModel, create_engine


def test_standard_statements_reconcile_to_ledger() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Statements", profile=WorkspaceProfile.BUSINESS, base_currency="USD")
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ledger = LedgerService(session, organization_id=workspace.id)
        cash = ledger.create_account("Cash", "ASSET", "1000")
        equity = ledger.create_account("Equity", "EQUITY", "3000")
        revenue = ledger.create_account("Revenue", "REVENUE", "4000")
        expense = ledger.create_account("Expense", "EXPENSE", "6000")

        ledger.post_transaction(
            date(2026, 1, 1),
            "Opening",
            [
                {"account_id": cash.id, "debit": Decimal("1000"), "credit": Decimal("0")},
                {"account_id": equity.id, "debit": Decimal("0"), "credit": Decimal("1000")},
            ],
        )
        ledger.post_transaction(
            date(2026, 1, 2),
            "Sale",
            [
                {"account_id": cash.id, "debit": Decimal("250"), "credit": Decimal("0")},
                {"account_id": revenue.id, "debit": Decimal("0"), "credit": Decimal("250")},
            ],
        )
        ledger.post_transaction(
            date(2026, 1, 3),
            "Expense",
            [
                {"account_id": expense.id, "debit": Decimal("40"), "credit": Decimal("0")},
                {"account_id": cash.id, "debit": Decimal("0"), "credit": Decimal("40")},
            ],
        )

        service = FinancialStatementService(session, workspace)
        income = service.income_statement()
        balance = service.balance_sheet()

        assert income.total_revenue == Decimal("250.0000")
        assert income.total_expenses == Decimal("40.0000")
        assert income.net_income == Decimal("210.0000")
        assert balance.total_assets == Decimal("1210.0000")
        assert balance.total_equity == Decimal("1000.0000")
        assert balance.current_earnings == Decimal("210.0000")
        assert balance.equation_difference == Decimal("0.0000")
