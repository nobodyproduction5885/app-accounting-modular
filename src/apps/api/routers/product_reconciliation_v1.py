"""Versioned financial-account and statement reconciliation API."""

from __future__ import annotations

from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..db import get_session
from ..models.models import AccountingModule, FinancialAccount, User
from ..reconciliation_schemas import (
    FinancialAccountCreateV1,
    FinancialAccountReadV1,
    ReconciliationReadV1,
    StatementImportCreateV1,
    StatementImportReadV1,
    StatementLineMatchV1,
    StatementLineReadV1,
)
from ..security import get_current_organization, get_current_user
from ..services.statement_reconciliation_service import StatementReconciliationService
from ..services.workspace_module_service import require_module

router = APIRouter(prefix="/api/v1", tags=["product-v1-reconciliation"])


def _statement_read(
    service: StatementReconciliationService,
    record: object,
) -> StatementImportReadV1:
    statement = record
    lines = service.lines(statement.id)  # type: ignore[attr-defined]
    return StatementImportReadV1(
        id=statement.id,  # type: ignore[attr-defined]
        financial_account_id=statement.financial_account_id,  # type: ignore[attr-defined]
        source_reference=statement.source_reference,  # type: ignore[attr-defined]
        fingerprint=statement.fingerprint,  # type: ignore[attr-defined]
        statement_start=statement.statement_start,  # type: ignore[attr-defined]
        statement_end=statement.statement_end,  # type: ignore[attr-defined]
        ending_balance=statement.ending_balance,  # type: ignore[attr-defined]
        status=statement.status,  # type: ignore[attr-defined]
        lines=[StatementLineReadV1.model_validate(line) for line in lines],
    )


def _service(
    workspace_id: int,
    session: Session,
    current_user: User,
) -> tuple[StatementReconciliationService, bool]:
    context = get_current_organization(
        organization_id=workspace_id,
        session=session,
        current_user=current_user,
    )
    try:
        require_module(session, context.organization, AccountingModule.RECONCILIATION)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    can_manage = bool(context.membership.is_admin or context.membership.can_manage_ledger)
    return StatementReconciliationService(session, context.organization), can_manage


@router.get("/workspaces/{workspace_id}/financial-accounts", response_model=list[FinancialAccountReadV1])
def list_financial_accounts(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[FinancialAccountReadV1]:
    service, _ = _service(workspace_id, session, current_user)
    rows = session.exec(
        select(FinancialAccount)
        .where(FinancialAccount.organization_id == service.organization_id)
        .order_by(cast(Any, FinancialAccount.name))
    )
    return [FinancialAccountReadV1.model_validate(row) for row in rows]


@router.post("/workspaces/{workspace_id}/financial-accounts", response_model=FinancialAccountReadV1, status_code=201)
def create_financial_account(
    workspace_id: int,
    payload: FinancialAccountCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> FinancialAccountReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Ledger access is required")
    try:
        account = service.create_financial_account(
            name=payload.name,
            type=payload.type,
            ledger_account_id=payload.ledger_account_id,
            currency=payload.currency or service.organization.base_currency,
            institution_name=payload.institution_name,
            last_four=payload.last_four,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return FinancialAccountReadV1.model_validate(account)


@router.get(
    "/workspaces/{workspace_id}/financial-accounts/{financial_account_id}/statements",
    response_model=list[StatementImportReadV1],
)
def list_statements(
    workspace_id: int,
    financial_account_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[StatementImportReadV1]:
    service, _can_manage = _service(workspace_id, session, current_user)
    try:
        records = service.statement_imports(financial_account_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [_statement_read(service, record) for record in records]


@router.get(
    "/workspaces/{workspace_id}/financial-accounts/{financial_account_id}/statements/{statement_import_id}",
    response_model=StatementImportReadV1,
)
def get_statement(
    workspace_id: int,
    financial_account_id: int,
    statement_import_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> StatementImportReadV1:
    service, _can_manage = _service(workspace_id, session, current_user)
    try:
        record = service.require_statement_import(financial_account_id, statement_import_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _statement_read(service, record)


@router.post(
    "/workspaces/{workspace_id}/financial-accounts/{financial_account_id}/statements",
    response_model=StatementImportReadV1,
    status_code=201,
)
def import_statement(
    workspace_id: int,
    financial_account_id: int,
    payload: StatementImportCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> StatementImportReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Ledger access is required")
    try:
        record = service.import_statement(
            financial_account_id,
            source_reference=payload.source_reference,
            statement_start=payload.statement_start,
            statement_end=payload.statement_end,
            ending_balance=payload.ending_balance,
            lines=payload.lines,
            imported_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _statement_read(service, record)


@router.post(
    "/workspaces/{workspace_id}/financial-accounts/{financial_account_id}/lines/{line_id}/resolve",
    response_model=StatementLineReadV1,
)
def resolve_statement_line(
    workspace_id: int,
    financial_account_id: int,
    line_id: int,
    payload: StatementLineMatchV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> StatementLineReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Ledger access is required")
    try:
        line = service.resolve_line(
            financial_account_id,
            line_id,
            transaction_id=payload.transaction_id,
            counter_account_id=payload.counter_account_id,
            ignore=payload.ignore,
            resolved_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return StatementLineReadV1.model_validate(line)


@router.post(
    "/workspaces/{workspace_id}/financial-accounts/{financial_account_id}/statements/{statement_import_id}/reconcile",
    response_model=ReconciliationReadV1,
)
def reconcile_statement(
    workspace_id: int,
    financial_account_id: int,
    statement_import_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReconciliationReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Ledger access is required")
    try:
        record = service.reconcile(
            financial_account_id,
            statement_import_id,
            completed_by_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ReconciliationReadV1.model_validate(record)
