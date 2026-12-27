from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.api.arap_schemas import BusinessDocumentCreateV1, BusinessDocumentLineInputV1
from apps.api.models.models import (
    AccountType,
    BusinessDocumentStatus,
    BusinessDocumentType,
    ContactRole,
    Organization,
    WorkspaceProfile,
)
from apps.api.services.arap_service import ArApService
from apps.api.services.ledger_service import LedgerService
from sqlmodel import Session, SQLModel, create_engine


def _setup():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    workspace = Organization(name="Business", profile=WorkspaceProfile.BUSINESS)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)
    ledger = LedgerService(session, organization_id=workspace.id)
    cash = ledger.create_account("Cash", AccountType.ASSET, "1000")
    ar = ledger.create_account("Accounts Receivable", AccountType.ASSET, "1100")
    ap = ledger.create_account("Accounts Payable", AccountType.LIABILITY, "2000")
    revenue = ledger.create_account("Revenue", AccountType.REVENUE, "4000")
    expense = ledger.create_account("Expense", AccountType.EXPENSE, "6000")
    service = ArApService(session, workspace)
    service.update_settings(
        receivable_account_id=ar.id,
        payable_account_id=ap.id,
        default_cash_account_id=cash.id,
        updated_by_id=None,
    )
    return engine, session, workspace, service, cash, ar, ap, revenue, expense


def test_invoice_post_partial_payment_and_aging() -> None:
    engine, session, workspace, service, cash, ar, ap, revenue, expense = _setup()
    try:
        customer = service.create_contact(name="Customer", role=ContactRole.CUSTOMER, email=None)
        invoice = service.create_document(
            BusinessDocumentCreateV1(
                document_type=BusinessDocumentType.INVOICE,
                document_number="INV-001",
                contact_id=customer.id,
                issue_date=date(2026, 9, 1),
                due_date=date(2026, 9, 15),
                lines=[
                    BusinessDocumentLineInputV1(
                        description="Service",
                        quantity=Decimal("2"),
                        unit_amount=Decimal("50.1250"),
                        account_id=revenue.id,
                    )
                ],
            ),
            created_by_id=None,
        )
        posted = service.post_document(invoice.id)
        assert posted.status == BusinessDocumentStatus.OPEN
        assert posted.balance_due == Decimal("100.2500")

        payment = service.apply_payment(
            invoice.id,
            payment_date=date(2026, 9, 20),
            amount=Decimal("40.2500"),
            source_reference="receipt-1",
            cash_account_id=None,
            applied_by_id=None,
        )
        assert payment.amount == Decimal("40.2500")
        refreshed = service.require_document(invoice.id)
        assert refreshed.status == BusinessDocumentStatus.PARTIALLY_PAID
        assert refreshed.balance_due == Decimal("60.0000")

        aging = service.aging(BusinessDocumentType.INVOICE, as_of=date(2026, 9, 29))
        assert aging.total_due == Decimal("60.0000")
        assert aging.days_1_30 == Decimal("60.0000")
    finally:
        session.close()
        engine.dispose()


def test_bill_payment_and_unpaid_void_reversal() -> None:
    engine, session, workspace, service, cash, ar, ap, revenue, expense = _setup()
    try:
        vendor = service.create_contact(name="Vendor", role=ContactRole.VENDOR, email=None)
        bill = service.create_document(
            BusinessDocumentCreateV1(
                document_type=BusinessDocumentType.BILL,
                document_number="BILL-001",
                contact_id=vendor.id,
                issue_date=date(2026, 9, 1),
                due_date=date(2026, 9, 30),
                lines=[
                    BusinessDocumentLineInputV1(
                        description="Supplies",
                        quantity=Decimal("1"),
                        unit_amount=Decimal("75"),
                        account_id=expense.id,
                    )
                ],
            ),
            created_by_id=None,
        )
        service.post_document(bill.id)
        service.apply_payment(
            bill.id,
            payment_date=date(2026, 9, 10),
            amount=Decimal("75"),
            source_reference="payment-1",
            cash_account_id=None,
            applied_by_id=None,
        )
        assert service.require_document(bill.id).status == BusinessDocumentStatus.PAID

        invoice = service.create_document(
            BusinessDocumentCreateV1(
                document_type=BusinessDocumentType.INVOICE,
                document_number="INV-VOID",
                contact_id=service.create_contact(name="Void Customer", role=ContactRole.CUSTOMER, email=None).id,
                issue_date=date(2026, 9, 2),
                lines=[
                    BusinessDocumentLineInputV1(
                        description="Void service",
                        quantity=Decimal("1"),
                        unit_amount=Decimal("25"),
                        account_id=revenue.id,
                    )
                ],
            ),
            created_by_id=None,
        )
        service.post_document(invoice.id)
        voided = service.void_document(invoice.id, void_date=date(2026, 9, 3))
        assert voided.status == BusinessDocumentStatus.VOID
        assert voided.balance_due == Decimal("0.0000")
    finally:
        session.close()
        engine.dispose()
