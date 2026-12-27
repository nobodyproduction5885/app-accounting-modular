"""Versioned user-oriented product API."""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from io import StringIO
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlmodel import Session, select

from ..db import get_session
from ..models.models import (
    Account,
    AccountingModule,
    AccountType,
    FinancialAccount,
    FinancialAccountType,
    JournalEntry,
    Membership,
    Organization,
    Transaction,
    User,
)
from ..product_schemas import (
    AccountCreateV1,
    AccountReadV1,
    AccountUpdateV1,
    BalanceSheetV1,
    CashActivityLineV1,
    CashActivityV1,
    GeneralLedgerLineV1,
    IncomeStatementV1,
    StatementLineV1,
    TransactionCreateV1,
    TransactionImportCommitV1,
    TransactionImportPreviewRequestV1,
    TransactionImportPreviewV1,
    TransactionPostingV1,
    TransactionReadV1,
    TrialBalanceLineV1,
    TrialBalanceV1,
    WorkspaceCreateV1,
    WorkspaceSummaryV1,
)
from ..schemas import WorkspaceModuleRead, WorkspaceModuleUpdate, WorkspaceRead, WorkspaceSettingsUpdate
from ..security import get_current_organization, get_current_user
from ..services.financial_statement_service import FinancialStatementService, StatementLine
from ..services.ledger_service import LedgerService, TrialBalanceRow
from ..services.period_lock import PeriodPostingError
from ..services.transaction_import_service import commit_transaction_rows, parse_transaction_csv
from ..services.workspace_module_service import (
    MODULE_DEPENDENCIES,
    effective_module_state,
    require_module,
    set_module_enabled,
)
from ..services.workspace_onboarding_service import create_workspace
from ..utils.csv_safety import safe_csv_text

router = APIRouter(prefix="/api/v1", tags=["product-v1"])


def _workspace(
    session: Session,
    current_user: User,
    workspace_id: int,
) -> tuple[Organization, Membership]:
    context = get_current_organization(
        organization_id=workspace_id,
        session=session,
        current_user=current_user,
    )
    return context.organization, context.membership


def _require_ledger_access(membership: Membership) -> None:
    if not (membership.is_admin or membership.can_manage_ledger):
        raise HTTPException(status_code=403, detail="Ledger access is required")


def _require_product_module(
    session: Session,
    workspace: Organization,
    module: AccountingModule,
) -> None:
    try:
        require_module(session, workspace, module)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _statement_line(line: StatementLine) -> StatementLineV1:
    return StatementLineV1(
        account_id=line.account_id,
        account_code=line.account_code,
        account_name=line.account_name,
        account_type=line.account_type,
        amount=line.amount,
    )


def _transaction_read(session: Session, transaction: Transaction) -> TransactionReadV1:
    if transaction.id is None:
        raise ValueError("Transaction missing identifier")
    statement = (
        select(JournalEntry, Account)
        .join(Account, cast(Any, Account.id) == cast(Any, JournalEntry.account_id))
        .where(JournalEntry.transaction_id == transaction.id)
        .order_by(cast(Any, JournalEntry.id))
    )
    postings = [
        TransactionPostingV1(
            account_id=int(entry.account_id),
            account_code=account.code,
            account_name=account.name,
            debit=Decimal(str(entry.debit)),
            credit=Decimal(str(entry.credit)),
            currency=entry.currency,
        )
        for entry, account in session.exec(statement)
    ]
    return TransactionReadV1(
        id=transaction.id,
        date=transaction.date,
        description=transaction.description,
        source_reference=transaction.external_ref,
        postings=postings,
    )


def _same_transaction_payload(existing: TransactionReadV1, payload: TransactionCreateV1) -> bool:
    requested = sorted(
        (
            posting.account_id,
            Decimal(str(posting.debit)),
            Decimal(str(posting.credit)),
            posting.currency or "",
        )
        for posting in payload.postings
    )
    actual = sorted(
        (posting.account_id, posting.debit, posting.credit, posting.currency or "") for posting in existing.postings
    )
    return existing.date == payload.date and existing.description == payload.description and requested == actual


@router.post("/workspaces", response_model=WorkspaceSummaryV1, status_code=201)
def create_workspace_v1(
    payload: WorkspaceCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceSummaryV1:
    workspace = create_workspace(
        session,
        current_user,
        name=payload.name,
        profile=payload.profile,
        base_currency=payload.base_currency,
        fiscal_year_start_month=payload.fiscal_year_start_month,
        timezone=payload.timezone,
        locale=payload.locale,
        create_starter_accounts=payload.create_starter_accounts,
    )
    return WorkspaceSummaryV1.model_validate(workspace)


@router.get("/workspaces", response_model=list[WorkspaceSummaryV1])
def list_workspaces_v1(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceSummaryV1]:
    if current_user.id is None:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    statement = (
        select(Organization)
        .join(Membership, cast(Any, Membership.organization_id) == cast(Any, Organization.id))
        .where(Membership.user_id == current_user.id)
        .where(Organization.is_active == True)  # noqa: E712
        .order_by(cast(Any, Organization.name), cast(Any, Organization.id))
    )
    return [WorkspaceSummaryV1.model_validate(row) for row in session.exec(statement)]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceRead)
def get_workspace_v1(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceRead:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    return WorkspaceRead.model_validate(workspace)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceRead)
def update_workspace_v1(
    workspace_id: int,
    payload: WorkspaceSettingsUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceRead:
    workspace, membership = _workspace(session, current_user, workspace_id)
    if not membership.is_admin:
        raise HTTPException(status_code=403, detail="Workspace settings require administrator access")
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in updates.items():
        setattr(workspace, key, value)
    workspace.updated_at = datetime.now(UTC)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)
    return WorkspaceRead.model_validate(workspace)


@router.get("/workspaces/{workspace_id}/modules", response_model=list[WorkspaceModuleRead])
def list_workspace_modules_v1(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceModuleRead]:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    state = effective_module_state(session, workspace)
    return [
        WorkspaceModuleRead(
            module=module,
            enabled=state[module][0],
            source=state[module][1],
            dependencies=sorted(MODULE_DEPENDENCIES[module], key=lambda item: item.value),
        )
        for module in AccountingModule
    ]


@router.patch("/workspaces/{workspace_id}/modules", response_model=list[WorkspaceModuleRead])
def update_workspace_module_v1(
    workspace_id: int,
    payload: WorkspaceModuleUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceModuleRead]:
    workspace, membership = _workspace(session, current_user, workspace_id)
    if not membership.is_admin:
        raise HTTPException(status_code=403, detail="Workspace modules require administrator access")
    try:
        state = set_module_enabled(
            session,
            workspace,
            payload.module,
            payload.enabled,
            updated_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return [
        WorkspaceModuleRead(
            module=module,
            enabled=state[module][0],
            source=state[module][1],
            dependencies=sorted(MODULE_DEPENDENCIES[module], key=lambda item: item.value),
        )
        for module in AccountingModule
    ]


@router.get("/workspaces/{workspace_id}/accounts", response_model=list[AccountReadV1])
def list_accounts_v1(
    workspace_id: int,
    include_inactive: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[AccountReadV1]:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    statement = select(Account).where(Account.organization_id == workspace.id)
    if not include_inactive:
        statement = statement.where(Account.is_active == True)  # noqa: E712
    statement = statement.order_by(cast(Any, Account.code), cast(Any, Account.name))
    return [AccountReadV1.model_validate(account) for account in session.exec(statement)]


@router.post("/workspaces/{workspace_id}/accounts", response_model=AccountReadV1, status_code=201)
def create_account_v1(
    workspace_id: int,
    payload: AccountCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> AccountReadV1:
    workspace, membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    _require_ledger_access(membership)
    ledger = LedgerService(session, organization_id=workspace_id)
    try:
        account = ledger.create_account(
            name=payload.name,
            type=payload.type,
            code=payload.code,
            currency=(payload.currency or workspace.base_currency).upper(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return AccountReadV1.model_validate(account)


@router.patch("/workspaces/{workspace_id}/accounts/{account_id}", response_model=AccountReadV1)
def update_account_v1(
    workspace_id: int,
    account_id: int,
    payload: AccountUpdateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> AccountReadV1:
    workspace, membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    _require_ledger_access(membership)
    account = session.get(Account, account_id)
    if account is None or account.organization_id != workspace_id:
        raise HTTPException(status_code=404, detail="Account not found")

    updates = payload.model_dump(exclude_unset=True)
    new_code = updates.get("code")
    if new_code is not None and new_code != account.code:
        conflict = session.exec(
            select(Account).where(
                Account.organization_id == workspace_id,
                Account.code == new_code,
                Account.id != account_id,
            )
        ).first()
        if conflict is not None:
            raise HTTPException(status_code=409, detail="Account code already exists")

    if updates.get("name") is not None:
        account.name = str(updates["name"]).strip()
    if "code" in updates:
        account.code = cast(str | None, updates["code"])
    if updates.get("is_active") is not None:
        account.is_active = bool(updates["is_active"])

    session.add(account)
    session.commit()
    session.refresh(account)
    return AccountReadV1.model_validate(account)


@router.get("/workspaces/{workspace_id}/transactions", response_model=list[TransactionReadV1])
def list_transactions_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[TransactionReadV1]:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    statement = select(Transaction).where(Transaction.organization_id == workspace_id)
    if start_date is not None:
        statement = statement.where(Transaction.date >= start_date)
    if end_date is not None:
        statement = statement.where(Transaction.date <= end_date)
    statement = (
        statement.order_by(cast(Any, Transaction.date).desc(), cast(Any, Transaction.id).desc())
        .offset(offset)
        .limit(limit)
    )
    return [_transaction_read(session, transaction) for transaction in session.exec(statement)]


@router.post("/workspaces/{workspace_id}/transactions", response_model=TransactionReadV1, status_code=201)
def post_transaction_v1(
    workspace_id: int,
    payload: TransactionCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> TransactionReadV1:
    workspace, membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    _require_ledger_access(membership)

    if payload.source_reference:
        existing = session.exec(
            select(Transaction).where(
                Transaction.organization_id == workspace_id,
                Transaction.external_ref == payload.source_reference,
            )
        ).first()
        if existing is not None:
            serialized = _transaction_read(session, existing)
            if _same_transaction_payload(serialized, payload):
                return serialized
            raise HTTPException(
                status_code=409,
                detail="source_reference already exists with different transaction data",
            )

    ledger = LedgerService(session, organization_id=workspace_id)
    try:
        transaction = ledger.post_transaction(
            payload.date,
            payload.description,
            [posting.to_ledger_dict() for posting in payload.postings],
            source="api-v1",
            source_reference=payload.source_reference,
        )
    except PeriodPostingError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _transaction_read(session, transaction)


@router.post(
    "/workspaces/{workspace_id}/imports/transactions/preview",
    response_model=TransactionImportPreviewV1,
)
def preview_transaction_import_v1(
    workspace_id: int,
    payload: TransactionImportPreviewRequestV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> TransactionImportPreviewV1:
    workspace, membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    _require_ledger_access(membership)
    return parse_transaction_csv(payload.csv_text)


@router.post(
    "/workspaces/{workspace_id}/imports/transactions/commit",
    response_model=list[TransactionReadV1],
)
def commit_transaction_import_v1(
    workspace_id: int,
    payload: TransactionImportCommitV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[TransactionReadV1]:
    workspace, membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.BOOKKEEPING)
    _require_ledger_access(membership)
    try:
        ids = commit_transaction_rows(session, workspace, payload.rows, source=payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    transactions = [session.get(Transaction, transaction_id) for transaction_id in ids]
    return [_transaction_read(session, transaction) for transaction in transactions if transaction is not None]


@router.get("/workspaces/{workspace_id}/reports/trial-balance", response_model=TrialBalanceV1)
def trial_balance_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> TrialBalanceV1:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    result = LedgerService(session, organization_id=workspace_id).trial_balance(
        start_date=start_date,
        end_date=end_date,
        currency=workspace.base_currency,
    )
    rows = [
        TrialBalanceLineV1(
            account_id=row.account_id,
            account_code=row.account_code,
            account_name=row.account_name,
            account_type=row.account_type,
            currency=row.currency,
            debit=row.debit,
            credit=row.credit,
            balance=row.balance,
        )
        for row in cast(list[TrialBalanceRow], result["rows"])
    ]
    return TrialBalanceV1(
        rows=rows,
        total_debit=Decimal(str(result["total_debit"])),
        total_credit=Decimal(str(result["total_credit"])),
    )


@router.get(
    "/workspaces/{workspace_id}/reports/general-ledger",
    response_model=list[GeneralLedgerLineV1],
)
def general_ledger_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: int | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[GeneralLedgerLineV1]:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    statement = (
        select(JournalEntry, Transaction, Account)
        .join(Transaction, cast(Any, Transaction.id) == cast(Any, JournalEntry.transaction_id))
        .join(Account, cast(Any, Account.id) == cast(Any, JournalEntry.account_id))
        .where(Transaction.organization_id == workspace_id)
    )
    if start_date is not None:
        statement = statement.where(Transaction.date >= start_date)
    if end_date is not None:
        statement = statement.where(Transaction.date <= end_date)
    if account_id is not None:
        statement = statement.where(JournalEntry.account_id == account_id)
    statement = (
        statement.order_by(
            cast(Any, Transaction.date),
            cast(Any, Transaction.id),
            cast(Any, JournalEntry.id),
        )
        .offset(offset)
        .limit(limit)
    )
    return [
        GeneralLedgerLineV1(
            transaction_id=int(transaction.id),
            date=transaction.date,
            description=transaction.description,
            source_reference=transaction.external_ref,
            account_id=int(entry.account_id),
            account_code=account.code,
            account_name=account.name,
            debit=Decimal(str(entry.debit)),
            credit=Decimal(str(entry.credit)),
            currency=entry.currency,
        )
        for entry, transaction, account in session.exec(statement)
        if transaction.id is not None
    ]


@router.get("/workspaces/{workspace_id}/reports/cash-activity", response_model=CashActivityV1)
def cash_activity_v1(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> CashActivityV1:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)

    financial_ids = set(
        session.exec(
            select(FinancialAccount.ledger_account_id).where(
                FinancialAccount.organization_id == workspace_id,
                cast(Any, FinancialAccount.type).in_([FinancialAccountType.BANK, FinancialAccountType.CASH]),
                FinancialAccount.is_active == True,  # noqa: E712
            )
        )
    )
    statement = (
        select(JournalEntry, Transaction, Account)
        .join(Transaction, cast(Any, Transaction.id) == cast(Any, JournalEntry.transaction_id))
        .join(Account, cast(Any, Account.id) == cast(Any, JournalEntry.account_id))
        .where(Transaction.organization_id == workspace_id)
        .where(Account.type == AccountType.ASSET)
        .order_by(cast(Any, Transaction.date))
    )
    monthly: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    current_cash = Decimal("0")
    for entry, transaction, account in session.exec(statement):
        if financial_ids:
            if account.id not in financial_ids:
                continue
        elif "cash" not in account.name.lower() and "bank" not in account.name.lower():
            continue
        net = Decimal(str(entry.debit)) - Decimal(str(entry.credit))
        monthly[transaction.date.strftime("%Y-%m")] += net
        current_cash += net

    return CashActivityV1(
        currency=workspace.base_currency,
        current_cash=current_cash,
        activity=[CashActivityLineV1(period=period, net_change=amount) for period, amount in sorted(monthly.items())],
    )


@router.get(
    "/workspaces/{workspace_id}/reports/income-statement",
    response_model=IncomeStatementV1,
)
def income_statement_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> IncomeStatementV1:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    try:
        report = FinancialStatementService(session, workspace).income_statement(
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return IncomeStatementV1(
        start_date=report.start_date,
        end_date=report.end_date,
        currency=report.currency,
        revenue=[_statement_line(line) for line in report.revenue],
        expenses=[_statement_line(line) for line in report.expenses],
        total_revenue=report.total_revenue,
        total_expenses=report.total_expenses,
        net_income=report.net_income,
    )


@router.get(
    "/workspaces/{workspace_id}/reports/balance-sheet",
    response_model=BalanceSheetV1,
)
def balance_sheet_v1(
    workspace_id: int,
    as_of: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BalanceSheetV1:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    try:
        report = FinancialStatementService(session, workspace).balance_sheet(as_of=as_of)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return BalanceSheetV1(
        as_of=report.as_of,
        currency=report.currency,
        assets=[_statement_line(line) for line in report.assets],
        liabilities=[_statement_line(line) for line in report.liabilities],
        equity=[_statement_line(line) for line in report.equity],
        total_assets=report.total_assets,
        total_liabilities=report.total_liabilities,
        total_equity=report.total_equity,
        current_earnings=report.current_earnings,
        equation_difference=report.equation_difference,
    )


def _csv_response(filename: str, headers: Sequence[str], rows: Sequence[Sequence[object]]) -> Response:
    buffer = StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_csv_text(value) if isinstance(value, str) else value for value in row])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/workspaces/{workspace_id}/reports/income-statement.csv")
def income_statement_csv_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    report = FinancialStatementService(session, workspace).income_statement(start_date=start_date, end_date=end_date)
    rows: list[list[object]] = []
    for line in report.revenue:
        rows.append(["revenue", line.account_code or "", line.account_name, str(line.amount), report.currency])
    for line in report.expenses:
        rows.append(["expense", line.account_code or "", line.account_name, str(line.amount), report.currency])
    rows.extend(
        [
            ["summary", "", "Total revenue", str(report.total_revenue), report.currency],
            ["summary", "", "Total expenses", str(report.total_expenses), report.currency],
            ["summary", "", "Net income", str(report.net_income), report.currency],
        ]
    )
    return _csv_response(
        "income-statement.csv",
        ["section", "account_code", "account_name", "amount", "currency"],
        rows,
    )


@router.get("/workspaces/{workspace_id}/reports/balance-sheet.csv")
def balance_sheet_csv_v1(
    workspace_id: int,
    as_of: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    report = FinancialStatementService(session, workspace).balance_sheet(as_of=as_of)
    rows: list[list[object]] = []
    for section, lines in (
        ("asset", report.assets),
        ("liability", report.liabilities),
        ("equity", report.equity),
    ):
        for line in lines:
            rows.append([section, line.account_code or "", line.account_name, str(line.amount), report.currency])
    rows.extend(
        [
            ["summary", "", "Total assets", str(report.total_assets), report.currency],
            ["summary", "", "Total liabilities", str(report.total_liabilities), report.currency],
            ["summary", "", "Total equity", str(report.total_equity), report.currency],
            ["summary", "", "Current earnings", str(report.current_earnings), report.currency],
            ["summary", "", "Equation difference", str(report.equation_difference), report.currency],
        ]
    )
    return _csv_response(
        "balance-sheet.csv",
        ["section", "account_code", "account_name", "amount", "currency"],
        rows,
    )


@router.get("/workspaces/{workspace_id}/reports/trial-balance.csv")
def trial_balance_csv_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    result = LedgerService(session, organization_id=workspace_id).trial_balance(
        start_date=start_date,
        end_date=end_date,
        currency=workspace.base_currency,
    )
    rows = [
        [
            row.account_id,
            row.account_code or "",
            row.account_name,
            row.account_type.value,
            str(row.debit),
            str(row.credit),
            str(row.balance),
            row.currency,
        ]
        for row in cast(list[TrialBalanceRow], result["rows"])
    ]
    rows.append(
        [
            "",
            "",
            "TOTAL",
            "",
            str(result["total_debit"]),
            str(result["total_credit"]),
            "",
            workspace.base_currency,
        ]
    )
    return _csv_response(
        "trial-balance.csv",
        ["account_id", "account_code", "account_name", "account_type", "debit", "credit", "balance", "currency"],
        rows,
    )


@router.get("/workspaces/{workspace_id}/reports/general-ledger.csv")
def general_ledger_csv_v1(
    workspace_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: int | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    workspace, _membership = _workspace(session, current_user, workspace_id)
    _require_product_module(session, workspace, AccountingModule.REPORTING)
    statement = (
        select(JournalEntry, Transaction, Account)
        .join(Transaction, cast(Any, Transaction.id) == cast(Any, JournalEntry.transaction_id))
        .join(Account, cast(Any, Account.id) == cast(Any, JournalEntry.account_id))
        .where(Transaction.organization_id == workspace_id)
    )
    if start_date is not None:
        statement = statement.where(Transaction.date >= start_date)
    if end_date is not None:
        statement = statement.where(Transaction.date <= end_date)
    if account_id is not None:
        statement = statement.where(JournalEntry.account_id == account_id)
    statement = statement.order_by(cast(Any, Transaction.date), cast(Any, Transaction.id), cast(Any, JournalEntry.id))
    rows = [
        [
            transaction.id,
            transaction.date.isoformat(),
            transaction.description,
            transaction.external_ref or "",
            entry.account_id,
            account.code or "",
            account.name,
            str(entry.debit),
            str(entry.credit),
            entry.currency,
        ]
        for entry, transaction, account in session.exec(statement)
    ]
    return _csv_response(
        "general-ledger.csv",
        [
            "transaction_id",
            "date",
            "description",
            "source_reference",
            "account_id",
            "account_code",
            "account_name",
            "debit",
            "credit",
            "currency",
        ],
        rows,
    )


@router.get("/workspaces/{workspace_id}/reports/cash-activity.csv")
def cash_activity_csv_v1(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> Response:
    report = cash_activity_v1(workspace_id=workspace_id, session=session, current_user=current_user)
    rows = [[line.period, str(line.net_change), report.currency] for line in report.activity]
    rows.append(["current", str(report.current_cash), report.currency])
    return _csv_response("cash-activity.csv", ["period", "net_change", "currency"], rows)
