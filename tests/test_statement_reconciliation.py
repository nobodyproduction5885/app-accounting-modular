from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.api.models.models import (
    Account,
    FinancialAccountType,
    Organization,
    ReconciliationSessionStatus,
    StatementLineStatus,
    WorkspaceProfile,
)
from apps.api.reconciliation_schemas import StatementLineInputV1
from apps.api.services.ledger_service import LedgerService
from apps.api.services.statement_reconciliation_service import StatementReconciliationService
from sqlmodel import Session, SQLModel, create_engine


def test_statement_line_creation_and_reconciliation_to_zero() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Books", profile=WorkspaceProfile.BUSINESS, base_currency="USD")
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ledger = LedgerService(session, organization_id=workspace.id)
        bank = ledger.create_account("Bank", "ASSET", "1000")
        income = ledger.create_account("Income", "REVENUE", "4000")

        service = StatementReconciliationService(session, workspace)
        financial = service.create_financial_account(
            name="Checking",
            type=FinancialAccountType.BANK,
            ledger_account_id=bank.id,
            currency="USD",
            institution_name="Example Bank",
            last_four="1234",
        )
        statement = service.import_statement(
            financial.id,
            source_reference="sept-2026",
            statement_start=date(2026, 9, 1),
            statement_end=date(2026, 9, 30),
            ending_balance=Decimal("125.5000"),
            lines=[
                StatementLineInputV1(
                    date=date(2026, 9, 5),
                    description="Deposit",
                    amount=Decimal("125.5000"),
                    external_ref="deposit-1",
                )
            ],
            imported_by_id=None,
        )
        line = service.lines(statement.id)[0]
        resolved = service.resolve_line(
            financial.id,
            line.id,
            transaction_id=None,
            counter_account_id=income.id,
            ignore=False,
            resolved_by_id=None,
        )
        assert resolved.status == StatementLineStatus.CREATED

        reconciliation = service.reconcile(financial.id, statement.id, completed_by_id=None)
        assert reconciliation.status == ReconciliationSessionStatus.COMPLETE
        assert reconciliation.ledger_ending_balance == Decimal("125.5000")
        assert reconciliation.difference == Decimal("0.0000")


def test_statement_import_is_idempotent_by_fingerprint() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Books", profile=WorkspaceProfile.BUSINESS)
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ledger = LedgerService(session, organization_id=workspace.id)
        bank: Account = ledger.create_account("Bank", "ASSET", "1000")
        service = StatementReconciliationService(session, workspace)
        financial = service.create_financial_account(
            name="Checking",
            type=FinancialAccountType.BANK,
            ledger_account_id=bank.id,
            currency="USD",
            institution_name=None,
            last_four=None,
        )
        lines = [StatementLineInputV1(date=date(2026, 9, 1), description="Opening", amount=Decimal("10"))]
        first = service.import_statement(
            financial.id,
            source_reference="same",
            statement_start=None,
            statement_end=date(2026, 9, 30),
            ending_balance=Decimal("10"),
            lines=lines,
            imported_by_id=None,
        )
        second = service.import_statement(
            financial.id,
            source_reference="same",
            statement_start=None,
            statement_end=date(2026, 9, 30),
            ending_balance=Decimal("10"),
            lines=lines,
            imported_by_id=None,
        )
        assert first.id == second.id
