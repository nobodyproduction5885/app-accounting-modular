"""Everyday financial-account statement matching and reconciliation."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

from sqlmodel import Session, select

from ..models.models import (
    Account,
    FinancialAccount,
    FinancialAccountType,
    Organization,
    ReconciliationSession,
    ReconciliationSessionStatus,
    StatementImport,
    StatementImportStatus,
    StatementLine,
    StatementLineStatus,
    Transaction,
)
from ..reconciliation_schemas import StatementLineInputV1
from .ledger_service import LedgerService


def _fingerprint(
    financial_account_id: int,
    *,
    statement_start: object,
    statement_end: object,
    ending_balance: Decimal,
    lines: list[StatementLineInputV1],
) -> str:
    payload = {
        "financial_account_id": financial_account_id,
        "statement_start": str(statement_start or ""),
        "statement_end": str(statement_end),
        "ending_balance": str(ending_balance),
        "lines": [
            {
                "date": line.date.isoformat(),
                "description": line.description.strip(),
                "amount": str(line.amount),
                "external_ref": line.external_ref,
            }
            for line in lines
        ],
    }
    rendered = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(rendered).hexdigest()


class StatementReconciliationService:
    def __init__(self, session: Session, organization: Organization):
        if organization.id is None:
            raise ValueError("workspace missing identifier")
        self.session = session
        self.organization = organization
        self.organization_id = organization.id

    def create_financial_account(
        self,
        *,
        name: str,
        type: FinancialAccountType,
        ledger_account_id: int,
        currency: str,
        institution_name: str | None,
        last_four: str | None,
    ) -> FinancialAccount:
        ledger_account = self.session.get(Account, ledger_account_id)
        if ledger_account is None or ledger_account.organization_id != self.organization_id:
            raise ValueError("Linked ledger account not found for workspace")
        account = FinancialAccount(
            organization_id=self.organization_id,
            name=name.strip(),
            type=type,
            currency=currency.strip().upper(),
            ledger_account_id=ledger_account_id,
            institution_name=institution_name.strip() if institution_name else None,
            last_four=last_four,
        )
        self.session.add(account)
        self.session.commit()
        self.session.refresh(account)
        return account

    def require_financial_account(self, financial_account_id: int) -> FinancialAccount:
        account = self.session.get(FinancialAccount, financial_account_id)
        if account is None or account.organization_id != self.organization_id:
            raise ValueError("Financial account not found for workspace")
        return account

    def import_statement(
        self,
        financial_account_id: int,
        *,
        source_reference: str | None,
        statement_start: object,
        statement_end: Any,
        ending_balance: Decimal,
        lines: list[StatementLineInputV1],
        imported_by_id: int | None,
    ) -> StatementImport:
        self.require_financial_account(financial_account_id)
        digest = _fingerprint(
            financial_account_id,
            statement_start=statement_start,
            statement_end=statement_end,
            ending_balance=ending_balance,
            lines=lines,
        )
        existing = self.session.exec(
            select(StatementImport).where(
                StatementImport.organization_id == self.organization_id,
                StatementImport.financial_account_id == financial_account_id,
                StatementImport.fingerprint == digest,
            )
        ).one_or_none()
        if existing is not None:
            return existing

        record = StatementImport(
            organization_id=self.organization_id,
            financial_account_id=financial_account_id,
            source_reference=source_reference,
            fingerprint=digest,
            statement_start=statement_start,
            statement_end=statement_end,
            ending_balance=ending_balance,
            imported_by_id=imported_by_id,
        )
        self.session.add(record)
        try:
            self.session.flush()
            if record.id is None:
                raise ValueError("Statement import missing identifier")
            for line in lines:
                self.session.add(
                    StatementLine(
                        statement_import_id=record.id,
                        date=line.date,
                        description=line.description.strip(),
                        amount=line.amount,
                        external_ref=line.external_ref,
                    )
                )
            self.session.commit()
            self.session.refresh(record)
        except Exception:
            self.session.rollback()
            raise
        return record

    def statement_imports(self, financial_account_id: int) -> list[StatementImport]:
        """Return imports for one financial account, newest first."""

        self.require_financial_account(financial_account_id)
        return list(
            self.session.exec(
                select(StatementImport)
                .where(
                    StatementImport.organization_id == self.organization_id,
                    StatementImport.financial_account_id == financial_account_id,
                )
                .order_by(
                    cast(Any, StatementImport.statement_end).desc(),
                    cast(Any, StatementImport.id).desc(),
                )
            )
        )

    def require_statement_import(
        self,
        financial_account_id: int,
        statement_import_id: int,
    ) -> StatementImport:
        record = self.session.get(StatementImport, statement_import_id)
        if (
            record is None
            or record.organization_id != self.organization_id
            or record.financial_account_id != financial_account_id
        ):
            raise ValueError("Statement import not found for financial account")
        return record

    def lines(self, statement_import_id: int) -> list[StatementLine]:
        record = self.session.get(StatementImport, statement_import_id)
        if record is None or record.organization_id != self.organization_id:
            raise ValueError("Statement import not found for workspace")
        return list(
            self.session.exec(
                select(StatementLine)
                .where(StatementLine.statement_import_id == statement_import_id)
                .order_by(StatementLine.date, StatementLine.id)  # type: ignore[arg-type]
            )
        )

    def resolve_line(
        self,
        financial_account_id: int,
        line_id: int,
        *,
        transaction_id: int | None,
        counter_account_id: int | None,
        ignore: bool,
        resolved_by_id: int | None,
    ) -> StatementLine:
        financial = self.require_financial_account(financial_account_id)
        line = self.session.get(StatementLine, line_id)
        if line is None:
            raise ValueError("Statement line not found")
        statement = self.session.get(StatementImport, line.statement_import_id)
        if statement is None or statement.organization_id != self.organization_id:
            raise ValueError("Statement line not found for workspace")
        if statement.financial_account_id != financial_account_id:
            raise ValueError("Statement line belongs to another financial account")

        if ignore:
            if transaction_id is not None or counter_account_id is not None:
                raise ValueError("Ignored lines cannot also specify a transaction or counter account")
            line.status = StatementLineStatus.IGNORED
            line.matched_transaction_id = None
        elif transaction_id is not None:
            transaction = self.session.get(Transaction, transaction_id)
            if transaction is None or transaction.organization_id != self.organization_id:
                raise ValueError("Matching transaction not found for workspace")
            line.status = StatementLineStatus.MATCHED
            line.matched_transaction_id = transaction_id
        elif counter_account_id is not None:
            counter = self.session.get(Account, counter_account_id)
            if counter is None or counter.organization_id != self.organization_id:
                raise ValueError("Counter account not found for workspace")
            if counter.id == financial.ledger_account_id:
                raise ValueError("Counter account must differ from the financial ledger account")
            amount = Decimal(str(line.amount))
            if amount == 0:
                raise ValueError("Zero-amount statement lines cannot create a transaction")
            financial_posting: dict[str, object]
            counter_posting: dict[str, object]
            if amount > 0:
                financial_posting = {
                    "account_id": financial.ledger_account_id,
                    "debit": amount,
                    "credit": Decimal("0"),
                    "currency": financial.currency,
                }
                counter_posting = {
                    "account_id": counter.id,
                    "debit": Decimal("0"),
                    "credit": amount,
                    "currency": financial.currency,
                }
            else:
                absolute = -amount
                financial_posting = {
                    "account_id": financial.ledger_account_id,
                    "debit": Decimal("0"),
                    "credit": absolute,
                    "currency": financial.currency,
                }
                counter_posting = {
                    "account_id": counter.id,
                    "debit": absolute,
                    "credit": Decimal("0"),
                    "currency": financial.currency,
                }
            transaction = LedgerService(self.session, organization_id=self.organization_id).post_transaction(
                line.date,
                line.description,
                [financial_posting, counter_posting],
                source="statement-import",
                source_reference=line.external_ref or f"statement-line:{line.id}",
            )
            line.status = StatementLineStatus.CREATED
            line.matched_transaction_id = transaction.id
        else:
            raise ValueError("Choose a transaction, counter account, or ignore")

        line.resolved_at = datetime.now(UTC)
        line.resolved_by_id = resolved_by_id
        self.session.add(line)
        self.session.commit()
        self.session.refresh(line)
        return line

    def reconcile(
        self,
        financial_account_id: int,
        statement_import_id: int,
        *,
        completed_by_id: int | None,
    ) -> ReconciliationSession:
        financial = self.require_financial_account(financial_account_id)
        statement = self.session.get(StatementImport, statement_import_id)
        if (
            statement is None
            or statement.organization_id != self.organization_id
            or statement.financial_account_id != financial_account_id
        ):
            raise ValueError("Statement import not found for financial account")
        lines = self.lines(statement_import_id)
        unresolved = [line for line in lines if line.status == StatementLineStatus.UNMATCHED]
        if unresolved:
            raise ValueError(f"Statement has {len(unresolved)} unresolved line(s)")

        trial = LedgerService(self.session, organization_id=self.organization_id).trial_balance(
            end_date=statement.statement_end,
            currency=financial.currency,
        )
        account_totals = cast(dict[object, object], trial).get(financial.ledger_account_id)
        if not isinstance(account_totals, dict):
            raise ValueError("Linked ledger account is missing from trial balance")
        ledger_ending = Decimal(str(account_totals["net"]))
        difference = ledger_ending - Decimal(str(statement.ending_balance))

        existing = self.session.exec(
            select(ReconciliationSession).where(ReconciliationSession.statement_import_id == statement_import_id)
        ).one_or_none()
        record = existing or ReconciliationSession(
            organization_id=self.organization_id,
            financial_account_id=financial_account_id,
            statement_import_id=statement_import_id,
            statement_ending_balance=statement.ending_balance,
            ledger_ending_balance=ledger_ending,
            difference=difference,
        )
        record.statement_ending_balance = statement.ending_balance
        record.ledger_ending_balance = ledger_ending
        record.difference = difference
        if difference == 0:
            record.status = ReconciliationSessionStatus.COMPLETE
            record.completed_at = datetime.now(UTC)
            record.completed_by_id = completed_by_id
            statement.status = StatementImportStatus.RECONCILED
        else:
            record.status = ReconciliationSessionStatus.DRAFT
            record.completed_at = None
            record.completed_by_id = None
        self.session.add(record)
        self.session.add(statement)
        self.session.commit()
        self.session.refresh(record)
        return record
