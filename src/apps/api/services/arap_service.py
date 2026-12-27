"""Accounts-receivable/payable business-document accounting."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

from sqlmodel import Session, select

from ..arap_schemas import (
    AgingItemV1,
    AgingReportV1,
    BusinessDocumentCreateV1,
)
from ..models.models import (
    Account,
    AccountType,
    ArApSettings,
    BusinessDocument,
    BusinessDocumentLine,
    BusinessDocumentPayment,
    BusinessDocumentStatus,
    BusinessDocumentType,
    Contact,
    ContactRole,
    JournalEntry,
    Organization,
)
from .ledger_service import LedgerService


class ArApService:
    """Tenant-scoped invoice/bill posting, settlement, voiding, and aging."""

    def __init__(self, session: Session, organization: Organization):
        if organization.id is None:
            raise ValueError("workspace missing identifier")
        self.session = session
        self.organization = organization
        self.organization_id = organization.id

    def settings(self) -> ArApSettings | None:
        return self.session.exec(
            select(ArApSettings).where(ArApSettings.organization_id == self.organization_id)
        ).one_or_none()

    def update_settings(
        self,
        *,
        receivable_account_id: int | None,
        payable_account_id: int | None,
        default_cash_account_id: int | None,
        updated_by_id: int | None,
    ) -> ArApSettings:
        for account_id, expected, label in (
            (receivable_account_id, AccountType.ASSET, "receivable"),
            (payable_account_id, AccountType.LIABILITY, "payable"),
            (default_cash_account_id, AccountType.ASSET, "cash"),
        ):
            if account_id is None:
                continue
            account = self._account(account_id)
            if account.type != expected:
                raise ValueError(f"{label} control account must be {expected.value}")
        row = self.settings()
        if row is None:
            row = ArApSettings(
                organization_id=self.organization_id,
                receivable_account_id=receivable_account_id,
                payable_account_id=payable_account_id,
                default_cash_account_id=default_cash_account_id,
                updated_by_id=updated_by_id,
            )
        else:
            row.receivable_account_id = receivable_account_id
            row.payable_account_id = payable_account_id
            row.default_cash_account_id = default_cash_account_id
            row.updated_by_id = updated_by_id
            row.updated_at = datetime.now(UTC)
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return row

    def create_contact(
        self,
        *,
        name: str,
        role: ContactRole,
        email: str | None,
    ) -> Contact:
        contact = Contact(
            organization_id=self.organization_id,
            name=name.strip(),
            role=role,
            email=email.strip().lower() if email else None,
        )
        self.session.add(contact)
        self.session.commit()
        self.session.refresh(contact)
        return contact

    def contacts(self, *, include_inactive: bool = False) -> list[Contact]:
        statement = select(Contact).where(Contact.organization_id == self.organization_id)
        if not include_inactive:
            statement = statement.where(Contact.is_active == True)  # noqa: E712
        return list(self.session.exec(statement.order_by(cast(Any, Contact.name), cast(Any, Contact.id))))

    def create_document(
        self,
        payload: BusinessDocumentCreateV1,
        *,
        created_by_id: int | None,
    ) -> BusinessDocument:
        contact = self.contact(payload.contact_id)
        if payload.document_type == BusinessDocumentType.INVOICE and contact.role not in (
            ContactRole.CUSTOMER,
            ContactRole.BOTH,
        ):
            raise ValueError("Invoice contact must be a customer")
        if payload.document_type == BusinessDocumentType.BILL and contact.role not in (
            ContactRole.VENDOR,
            ContactRole.BOTH,
        ):
            raise ValueError("Bill contact must be a vendor")

        existing = self.session.exec(
            select(BusinessDocument).where(
                BusinessDocument.organization_id == self.organization_id,
                BusinessDocument.document_type == payload.document_type,
                BusinessDocument.document_number == payload.document_number.strip(),
            )
        ).first()
        if existing is not None:
            raise ValueError("Document number already exists for this type")

        line_rows: list[BusinessDocumentLine] = []
        subtotal = Decimal("0")
        for line in payload.lines:
            account = self._account(line.account_id)
            if payload.document_type == BusinessDocumentType.INVOICE:
                if account.type != AccountType.REVENUE:
                    raise ValueError("Invoice lines must post to REVENUE accounts")
            elif account.type not in (AccountType.EXPENSE, AccountType.ASSET):
                raise ValueError("Bill lines must post to EXPENSE or ASSET accounts")
            line_total = (Decimal(str(line.quantity)) * Decimal(str(line.unit_amount))).quantize(Decimal("0.0001"))
            subtotal += line_total
            line_rows.append(
                BusinessDocumentLine(
                    document_id=0,
                    description=line.description.strip(),
                    quantity=line.quantity,
                    unit_amount=line.unit_amount,
                    account_id=line.account_id,
                    line_total=line_total,
                )
            )
        if subtotal <= 0:
            raise ValueError("Document total must be greater than zero")

        document = BusinessDocument(
            organization_id=self.organization_id,
            document_type=payload.document_type,
            document_number=payload.document_number.strip(),
            contact_id=payload.contact_id,
            issue_date=payload.issue_date,
            due_date=payload.due_date,
            currency=(payload.currency or self.organization.base_currency).upper(),
            subtotal=subtotal,
            balance_due=Decimal("0"),
            created_by_id=created_by_id,
        )
        self.session.add(document)
        try:
            self.session.flush()
            if document.id is None:
                raise ValueError("Document missing identifier")
            for row in line_rows:
                row.document_id = document.id
                self.session.add(row)
            self.session.commit()
            self.session.refresh(document)
        except Exception:
            self.session.rollback()
            raise
        return document

    def documents(
        self,
        *,
        document_type: BusinessDocumentType | None = None,
        status: BusinessDocumentStatus | None = None,
    ) -> list[BusinessDocument]:
        statement = select(BusinessDocument).where(BusinessDocument.organization_id == self.organization_id)
        if document_type is not None:
            statement = statement.where(BusinessDocument.document_type == document_type)
        if status is not None:
            statement = statement.where(BusinessDocument.status == status)
        return list(
            self.session.exec(
                statement.order_by(
                    cast(Any, BusinessDocument.issue_date).desc(),
                    cast(Any, BusinessDocument.id).desc(),
                )
            )
        )

    def require_document(self, document_id: int) -> BusinessDocument:
        document = self.session.get(BusinessDocument, document_id)
        if document is None or document.organization_id != self.organization_id:
            raise ValueError("Document not found for workspace")
        return document

    def lines(self, document_id: int) -> list[BusinessDocumentLine]:
        self.require_document(document_id)
        return list(
            self.session.exec(
                select(BusinessDocumentLine)
                .where(BusinessDocumentLine.document_id == document_id)
                .order_by(cast(Any, BusinessDocumentLine.id))
            )
        )

    def payments(self, document_id: int) -> list[BusinessDocumentPayment]:
        self.require_document(document_id)
        return list(
            self.session.exec(
                select(BusinessDocumentPayment)
                .where(BusinessDocumentPayment.document_id == document_id)
                .order_by(cast(Any, BusinessDocumentPayment.applied_at), cast(Any, BusinessDocumentPayment.id))
            )
        )

    def post_document(self, document_id: int) -> BusinessDocument:
        document = self.require_document(document_id)
        if document.status == BusinessDocumentStatus.OPEN:
            return document
        if document.status != BusinessDocumentStatus.DRAFT:
            raise ValueError(f"Only DRAFT documents can be posted; current status is {document.status.value}")
        settings = self._require_settings(document.document_type)
        lines = self.lines(document_id)
        if not lines:
            raise ValueError("Document has no lines")

        control_account_id = (
            settings.receivable_account_id
            if document.document_type == BusinessDocumentType.INVOICE
            else settings.payable_account_id
        )
        assert control_account_id is not None
        postings: list[dict[str, object]] = []
        if document.document_type == BusinessDocumentType.INVOICE:
            postings.append(
                {
                    "account_id": control_account_id,
                    "debit": document.subtotal,
                    "credit": Decimal("0"),
                    "currency": document.currency,
                }
            )
            for line in lines:
                postings.append(
                    {
                        "account_id": line.account_id,
                        "debit": Decimal("0"),
                        "credit": line.line_total,
                        "currency": document.currency,
                    }
                )
        else:
            for line in lines:
                postings.append(
                    {
                        "account_id": line.account_id,
                        "debit": line.line_total,
                        "credit": Decimal("0"),
                        "currency": document.currency,
                    }
                )
            postings.append(
                {
                    "account_id": control_account_id,
                    "debit": Decimal("0"),
                    "credit": document.subtotal,
                    "currency": document.currency,
                }
            )

        transaction = LedgerService(self.session, organization_id=self.organization_id).post_transaction(
            document.issue_date,
            f"{document.document_type.value.title()} {document.document_number}",
            postings,
            source="ar-ap",
            source_reference=f"document:{document.id}:post",
        )
        document.posted_transaction_id = transaction.id
        document.balance_due = document.subtotal
        document.status = BusinessDocumentStatus.OPEN
        document.updated_at = datetime.now(UTC)
        self.session.add(document)
        self.session.commit()
        self.session.refresh(document)
        return document

    def apply_payment(
        self,
        document_id: int,
        *,
        payment_date: date,
        amount: Decimal,
        source_reference: str,
        cash_account_id: int | None,
        applied_by_id: int | None,
    ) -> BusinessDocumentPayment:
        document = self.require_document(document_id)
        if document.status not in (BusinessDocumentStatus.OPEN, BusinessDocumentStatus.PARTIALLY_PAID):
            raise ValueError("Payments require an open or partially-paid document")
        amount = Decimal(str(amount))
        if amount <= 0 or amount > document.balance_due:
            raise ValueError("Payment amount must be positive and not exceed the balance due")

        existing = self.session.exec(
            select(BusinessDocumentPayment).where(
                BusinessDocumentPayment.document_id == document_id,
                BusinessDocumentPayment.source_reference == source_reference,
            )
        ).one_or_none()
        if existing is not None:
            if Decimal(str(existing.amount)) == amount:
                return existing
            raise ValueError("Payment source_reference already exists with a different amount")

        settings = self._require_settings(document.document_type)
        chosen_cash_id = cash_account_id or settings.default_cash_account_id
        if chosen_cash_id is None:
            raise ValueError("A cash account is required to apply payment")
        cash = self._account(chosen_cash_id)
        if cash.type != AccountType.ASSET:
            raise ValueError("Payment cash account must be ASSET")

        control_id = (
            settings.receivable_account_id
            if document.document_type == BusinessDocumentType.INVOICE
            else settings.payable_account_id
        )
        assert control_id is not None
        if document.document_type == BusinessDocumentType.INVOICE:
            postings = [
                {"account_id": chosen_cash_id, "debit": amount, "credit": Decimal("0"), "currency": document.currency},
                {"account_id": control_id, "debit": Decimal("0"), "credit": amount, "currency": document.currency},
            ]
        else:
            postings = [
                {"account_id": control_id, "debit": amount, "credit": Decimal("0"), "currency": document.currency},
                {"account_id": chosen_cash_id, "debit": Decimal("0"), "credit": amount, "currency": document.currency},
            ]

        transaction = LedgerService(self.session, organization_id=self.organization_id).post_transaction(
            payment_date,
            f"Payment {document.document_type.value.title()} {document.document_number}",
            postings,
            source="ar-ap-payment",
            source_reference=f"document:{document.id}:payment:{source_reference}",
        )
        if transaction.id is None:
            raise ValueError("Payment transaction missing identifier")
        payment = BusinessDocumentPayment(
            document_id=document.id,
            transaction_id=transaction.id,
            amount=amount,
            source_reference=source_reference,
            applied_by_id=applied_by_id,
        )
        document.balance_due = (Decimal(str(document.balance_due)) - amount).quantize(Decimal("0.0001"))
        document.status = (
            BusinessDocumentStatus.PAID if document.balance_due == 0 else BusinessDocumentStatus.PARTIALLY_PAID
        )
        document.updated_at = datetime.now(UTC)
        self.session.add(payment)
        self.session.add(document)
        self.session.commit()
        self.session.refresh(payment)
        return payment

    def void_document(self, document_id: int, *, void_date: date) -> BusinessDocument:
        document = self.require_document(document_id)
        if document.status == BusinessDocumentStatus.VOID:
            return document
        if document.status == BusinessDocumentStatus.DRAFT:
            document.status = BusinessDocumentStatus.VOID
            document.balance_due = Decimal("0")
            document.updated_at = datetime.now(UTC)
            self.session.add(document)
            self.session.commit()
            self.session.refresh(document)
            return document
        if document.status != BusinessDocumentStatus.OPEN:
            raise ValueError("Partially-paid or paid documents cannot be voided directly")
        if self.payments(document_id):
            raise ValueError("Documents with payments cannot be voided directly")
        if document.posted_transaction_id is None:
            raise ValueError("Posted document is missing its ledger transaction")

        original = list(
            self.session.exec(select(JournalEntry).where(JournalEntry.transaction_id == document.posted_transaction_id))
        )
        if not original:
            raise ValueError("Posted document ledger transaction has no entries")
        reversal = [
            {
                "account_id": entry.account_id,
                "debit": Decimal(str(entry.credit)),
                "credit": Decimal(str(entry.debit)),
                "currency": entry.currency,
            }
            for entry in original
        ]
        LedgerService(self.session, organization_id=self.organization_id).post_transaction(
            void_date,
            f"Void {document.document_type.value.title()} {document.document_number}",
            reversal,
            source="ar-ap-void",
            source_reference=f"document:{document.id}:void",
        )
        document.status = BusinessDocumentStatus.VOID
        document.balance_due = Decimal("0")
        document.updated_at = datetime.now(UTC)
        self.session.add(document)
        self.session.commit()
        self.session.refresh(document)
        return document

    def aging(self, document_type: BusinessDocumentType, *, as_of: date) -> AgingReportV1:
        documents = [
            document
            for document in self.documents(document_type=document_type)
            if document.status in (BusinessDocumentStatus.OPEN, BusinessDocumentStatus.PARTIALLY_PAID)
            and Decimal(str(document.balance_due)) > 0
        ]
        buckets = {
            "current": Decimal("0"),
            "1-30": Decimal("0"),
            "31-60": Decimal("0"),
            "61-90": Decimal("0"),
            "91+": Decimal("0"),
        }
        items: list[AgingItemV1] = []
        for document in documents:
            contact = self.contact(document.contact_id)
            due = document.due_date or document.issue_date
            days = max((as_of - due).days, 0)
            if due >= as_of:
                bucket = "current"
            elif days <= 30:
                bucket = "1-30"
            elif days <= 60:
                bucket = "31-60"
            elif days <= 90:
                bucket = "61-90"
            else:
                bucket = "91+"
            balance = Decimal(str(document.balance_due))
            buckets[bucket] += balance
            if contact.id is None:
                raise ValueError("Contact missing identifier")
            items.append(
                AgingItemV1(
                    document_id=cast(int, document.id),
                    document_number=document.document_number,
                    contact_id=contact.id,
                    contact_name=contact.name,
                    due_date=document.due_date,
                    balance_due=balance,
                    days_overdue=days,
                    bucket=bucket,
                )
            )
        return AgingReportV1(
            document_type=document_type,
            as_of=as_of,
            currency=self.organization.base_currency,
            total_due=sum(buckets.values(), start=Decimal("0")),
            current=buckets["current"],
            days_1_30=buckets["1-30"],
            days_31_60=buckets["31-60"],
            days_61_90=buckets["61-90"],
            days_91_plus=buckets["91+"],
            items=items,
        )

    def _account(self, account_id: int) -> Account:
        account = self.session.get(Account, account_id)
        if account is None or account.organization_id != self.organization_id:
            raise ValueError(f"Account {account_id} not found for workspace")
        if not account.is_active:
            raise ValueError(f"Account {account_id} is inactive")
        return account

    def contact(self, contact_id: int) -> Contact:
        contact = self.session.get(Contact, contact_id)
        if contact is None or contact.organization_id != self.organization_id or not contact.is_active:
            raise ValueError("Contact not found for workspace")
        return contact

    def _require_settings(self, document_type: BusinessDocumentType) -> ArApSettings:
        settings = self.settings()
        if settings is None:
            raise ValueError("AR/AP control accounts are not configured")
        if document_type == BusinessDocumentType.INVOICE and settings.receivable_account_id is None:
            raise ValueError("Accounts receivable control account is not configured")
        if document_type == BusinessDocumentType.BILL and settings.payable_account_id is None:
            raise ValueError("Accounts payable control account is not configured")
        return settings
