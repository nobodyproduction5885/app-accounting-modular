"""Preview and commit deterministic bookkeeping transaction imports."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from io import StringIO

from sqlmodel import Session, select

from ..models.models import AccountType, Organization, Transaction
from ..product_schemas import TransactionImportPreviewV1, TransactionImportRowV1
from .ledger_service import LedgerService


def parse_transaction_csv(csv_text: str) -> TransactionImportPreviewV1:
    """Parse an account-line CSV into normalized rows without mutating state."""

    reader = csv.DictReader(StringIO(csv_text))
    required = {"date", "description", "account_code", "debit", "credit"}
    if reader.fieldnames is None:
        return TransactionImportPreviewV1(rows=[], transaction_count=0, account_codes=[], errors=["CSV has no header"])
    missing = sorted(required - {name.strip() for name in reader.fieldnames})
    if missing:
        return TransactionImportPreviewV1(
            rows=[],
            transaction_count=0,
            account_codes=[],
            errors=[f"Missing required column(s): {', '.join(missing)}"],
        )

    rows: list[TransactionImportRowV1] = []
    errors: list[str] = []
    transaction_keys: set[tuple[date, str, str | None]] = set()
    account_codes: set[str] = set()

    for row_number, raw in enumerate(reader, start=2):
        try:
            row_date = date.fromisoformat((raw.get("date") or "").strip())
            description = (raw.get("description") or "").strip()
            account_code = (raw.get("account_code") or "").strip()
            if not description:
                raise ValueError("description is required")
            if not account_code:
                raise ValueError("account_code is required")
            debit = Decimal((raw.get("debit") or "0").strip() or "0")
            credit = Decimal((raw.get("credit") or "0").strip() or "0")
            if debit < 0 or credit < 0 or (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
                raise ValueError("exactly one non-negative debit or credit is required")
            source_reference = (raw.get("source_reference") or "").strip() or None
            account_type_raw = (raw.get("account_type") or "").strip().upper()
            account_type = AccountType(account_type_raw) if account_type_raw else None
            item = TransactionImportRowV1(
                row_number=row_number,
                date=row_date,
                description=description,
                account_code=account_code,
                account_name=(raw.get("account_name") or "").strip() or None,
                account_type=account_type,
                currency=(raw.get("currency") or "").strip().upper() or None,
                debit=debit,
                credit=credit,
                source_reference=source_reference,
            )
            rows.append(item)
            transaction_keys.add((row_date, description, source_reference))
            account_codes.add(account_code)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"Row {row_number}: {exc}")

    return TransactionImportPreviewV1(
        rows=rows,
        transaction_count=len(transaction_keys),
        account_codes=sorted(account_codes),
        errors=errors,
    )


def commit_transaction_rows(
    session: Session,
    organization: Organization,
    rows: list[TransactionImportRowV1],
    *,
    source: str,
) -> list[int]:
    """Create missing accounts and post grouped imported transactions."""

    if organization.id is None:
        raise ValueError("workspace missing identifier")
    ledger = LedgerService(session, organization_id=organization.id)
    grouped: dict[tuple[date, str, str | None], list[dict[str, object]]] = defaultdict(list)

    for row in rows:
        try:
            account = ledger.require_account(row.account_code)
        except ValueError:
            if not row.account_name or row.account_type is None:
                raise ValueError(
                    f"Account {row.account_code} does not exist; "
                    "account_name and account_type are required to create it"
                ) from None
            account = ledger.create_account(
                name=row.account_name,
                type=row.account_type,
                code=row.account_code,
                currency=row.currency or organization.base_currency,
            )
        grouped[(row.date, row.description, row.source_reference)].append(
            {
                "account_id": account.id,
                "debit": row.debit,
                "credit": row.credit,
                "currency": row.currency or account.currency,
            }
        )

    transaction_ids: list[int] = []
    for (txn_date, description, source_reference), postings in grouped.items():
        if source_reference is not None:
            existing = session.exec(
                select(Transaction).where(
                    Transaction.organization_id == organization.id,
                    Transaction.external_ref == source_reference,
                )
            ).first()
            if existing is not None:
                if existing.id is None:
                    raise ValueError("Existing imported transaction missing identifier")
                transaction_ids.append(existing.id)
                continue
        transaction = ledger.post_transaction(
            txn_date,
            description,
            postings,
            source=source,
            source_reference=source_reference,
        )
        if transaction.id is None:
            raise ValueError("Imported transaction missing identifier")
        transaction_ids.append(transaction.id)
    return transaction_ids
