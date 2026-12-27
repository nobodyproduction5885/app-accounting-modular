"""Versioned product budget API."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..budget_schemas import (
    BudgetCreateV1,
    BudgetDetailV1,
    BudgetLineInputV1,
    BudgetLineReadV1,
    BudgetReadV1,
    BudgetReportLineV1,
    BudgetReportV1,
)
from ..db import get_session
from ..models.models import Account, AccountingModule, Budget, BudgetLine, User
from ..security import OrganizationContext, get_current_organization, get_current_user
from ..services.budget_service import BudgetService
from ..services.workspace_module_service import require_module

router = APIRouter(prefix="/api/v1", tags=["product-v1-budget"])


def _context(workspace_id: int, session: Session, current_user: User) -> OrganizationContext:
    context = get_current_organization(
        organization_id=workspace_id,
        session=session,
        current_user=current_user,
    )
    try:
        require_module(session, context.organization, AccountingModule.BUDGETING)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return context


def _detail(session: Session, budget: Budget) -> BudgetDetailV1:
    if budget.id is None:
        raise ValueError("Budget missing identifier")
    statement = (
        select(BudgetLine, Account)
        .join(Account, cast(Any, Account.id) == cast(Any, BudgetLine.account_id))
        .where(BudgetLine.budget_id == budget.id)
        .order_by(cast(Any, BudgetLine.period_start), cast(Any, Account.code), cast(Any, Account.name))
    )
    return BudgetDetailV1(
        id=budget.id,
        name=budget.name,
        start_date=budget.start_date,
        end_date=budget.end_date,
        currency=budget.currency,
        lines=[
            BudgetLineReadV1(
                id=line.id,
                account_id=line.account_id,
                account_code=account.code,
                account_name=account.name,
                period_start=line.period_start,
                amount=Decimal(str(line.amount)),
            )
            for line, account in session.exec(statement)
            if line.id is not None
        ],
    )


@router.get("/workspaces/{workspace_id}/budgets", response_model=list[BudgetReadV1])
def list_budgets(
    workspace_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[BudgetReadV1]:
    context = _context(workspace_id, session, current_user)
    statement = (
        select(Budget)
        .where(Budget.organization_id == context.organization.id)
        .order_by(cast(Any, Budget.start_date).desc(), cast(Any, Budget.name))
    )
    return [BudgetReadV1.model_validate(row) for row in session.exec(statement)]


@router.post("/workspaces/{workspace_id}/budgets", response_model=BudgetDetailV1, status_code=201)
def create_budget(
    workspace_id: int,
    payload: BudgetCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BudgetDetailV1:
    context = _context(workspace_id, session, current_user)
    if not (context.membership.is_admin or context.membership.can_manage_ledger):
        raise HTTPException(status_code=403, detail="Budget changes require ledger access")
    if payload.start_date > payload.end_date:
        raise HTTPException(status_code=400, detail="Budget start_date must not be after end_date")
    budget = Budget(
        organization_id=workspace_id,
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        currency=(payload.currency or context.organization.base_currency).upper(),
    )
    session.add(budget)
    session.commit()
    session.refresh(budget)
    return _detail(session, budget)


@router.get("/workspaces/{workspace_id}/budgets/{budget_id}", response_model=BudgetDetailV1)
def get_budget(
    workspace_id: int,
    budget_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BudgetDetailV1:
    _context(workspace_id, session, current_user)
    budget = session.get(Budget, budget_id)
    if budget is None or budget.organization_id != workspace_id:
        raise HTTPException(status_code=404, detail="Budget not found")
    return _detail(session, budget)


@router.put("/workspaces/{workspace_id}/budgets/{budget_id}/lines", response_model=BudgetDetailV1)
def replace_budget_lines(
    workspace_id: int,
    budget_id: int,
    payload: list[BudgetLineInputV1],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BudgetDetailV1:
    context = _context(workspace_id, session, current_user)
    if not (context.membership.is_admin or context.membership.can_manage_ledger):
        raise HTTPException(status_code=403, detail="Budget changes require ledger access")
    budget = session.get(Budget, budget_id)
    if budget is None or budget.organization_id != workspace_id:
        raise HTTPException(status_code=404, detail="Budget not found")

    seen: set[tuple[int, object]] = set()
    for item in payload:
        account = session.get(Account, item.account_id)
        if account is None or account.organization_id != workspace_id:
            raise HTTPException(status_code=404, detail=f"Account {item.account_id} not found")
        if not (budget.start_date <= item.period_start <= budget.end_date):
            raise HTTPException(status_code=400, detail="Budget line period is outside the budget range")
        key = (item.account_id, item.period_start)
        if key in seen:
            raise HTTPException(status_code=400, detail="Duplicate account/period budget line")
        seen.add(key)

    existing = list(session.exec(select(BudgetLine).where(BudgetLine.budget_id == budget_id)))
    for row in existing:
        session.delete(row)
    for item in payload:
        session.add(
            BudgetLine(
                budget_id=budget_id,
                account_id=item.account_id,
                period_start=item.period_start,
                amount=item.amount,
            )
        )
    session.commit()
    return _detail(session, budget)


@router.get("/workspaces/{workspace_id}/budgets/{budget_id}/report", response_model=BudgetReportV1)
def budget_report(
    workspace_id: int,
    budget_id: int,
    refresh: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BudgetReportV1:
    _context(workspace_id, session, current_user)
    budget = session.get(Budget, budget_id)
    if budget is None or budget.organization_id != workspace_id:
        raise HTTPException(status_code=404, detail="Budget not found")
    try:
        report = BudgetService(session).budget_vs_actual(budget_id, refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return BudgetReportV1(
        budget_id=budget_id,
        currency=budget.currency,
        total_budget=Decimal(str(report.total_budget)),
        total_actual=Decimal(str(report.total_actual)),
        total_variance=Decimal(str(report.total_variance)),
        lines=[
            BudgetReportLineV1(
                account_id=line.account_id,
                account_code=line.account_code,
                account_name=line.account_name,
                period_start=line.period_start,
                budget_amount=Decimal(str(line.budget_amount)),
                actual_amount=Decimal(str(line.actual_amount)),
                variance=Decimal(str(line.variance)),
            )
            for line in report.lines
        ],
    )
