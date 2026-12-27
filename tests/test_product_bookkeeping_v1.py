from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.api.models.models import Organization, WorkspaceProfile
from apps.api.services.ledger_service import LedgerService
from apps.api.services.transaction_import_service import commit_transaction_rows, parse_transaction_csv
from sqlmodel import Session, SQLModel, create_engine


def test_csv_preview_and_commit_are_decimal_safe() -> None:
    csv_text = """date,description,account_code,account_name,account_type,currency,debit,credit,source_reference
2026-09-01,Opening,1000,Cash,ASSET,USD,10.1001,0,open-1
2026-09-01,Opening,3000,Equity,EQUITY,USD,0,10.1001,open-1
"""
    preview = parse_transaction_csv(csv_text)
    assert preview.errors == []
    assert preview.transaction_count == 1
    assert preview.rows[0].debit == Decimal("10.1001")

    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Import", profile=WorkspaceProfile.BUSINESS, base_currency="USD")
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ids = commit_transaction_rows(session, workspace, preview.rows, source="csv-test")
        assert len(ids) == 1
        trial = LedgerService(session, organization_id=workspace.id).trial_balance()
        assert trial["total_debit"] == Decimal("10.1001")
        assert trial["total_credit"] == Decimal("10.1001")


def test_inactive_account_cannot_receive_new_posting() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Lifecycle", profile=WorkspaceProfile.BUSINESS)
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ledger = LedgerService(session, organization_id=workspace.id)
        cash = ledger.create_account("Cash", "ASSET", "1000")
        equity = ledger.create_account("Equity", "EQUITY", "3000")
        cash.is_active = False
        session.add(cash)
        session.commit()

        try:
            ledger.post_transaction(
                date(2026, 9, 1),
                "Blocked",
                [
                    {"account_id": cash.id, "debit": Decimal("1"), "credit": Decimal("0")},
                    {"account_id": equity.id, "debit": Decimal("0"), "credit": Decimal("1")},
                ],
            )
        except ValueError as exc:
            assert "inactive" in str(exc)
        else:
            raise AssertionError("Inactive account must reject new postings")
