"""Versioned deterministic categorization-rule product API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from ..categorization_schemas import (
    CategorizationRuleCreateV1,
    CategorizationRuleReadV1,
    CategorizationRuleUpdateV1,
    CategorizationSuggestionV1,
)
from ..db import get_session
from ..models.models import AccountingModule, CategorizationRuleKind, User
from ..security import get_current_organization, get_current_user
from ..services.categorization_rule_service import CategorizationRuleService
from ..services.workspace_module_service import require_module

router = APIRouter(prefix="/api/v1", tags=["product-v1-categorization"])


def _service(
    workspace_id: int,
    session: Session,
    current_user: User,
) -> tuple[CategorizationRuleService, bool]:
    context = get_current_organization(
        organization_id=workspace_id,
        session=session,
        current_user=current_user,
    )
    try:
        require_module(session, context.organization, AccountingModule.BOOKKEEPING)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    can_manage = bool(context.membership.is_admin or context.membership.can_manage_ledger)
    return CategorizationRuleService(session, context.organization), can_manage


@router.get(
    "/workspaces/{workspace_id}/categorization-rules",
    response_model=list[CategorizationRuleReadV1],
)
def list_rules(
    workspace_id: int,
    include_inactive: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[CategorizationRuleReadV1]:
    service, _can_manage = _service(workspace_id, session, current_user)
    return [CategorizationRuleReadV1.model_validate(rule) for rule in service.list(include_inactive=include_inactive)]


@router.post(
    "/workspaces/{workspace_id}/categorization-rules",
    response_model=CategorizationRuleReadV1,
    status_code=201,
)
def create_rule(
    workspace_id: int,
    payload: CategorizationRuleCreateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> CategorizationRuleReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Categorization rules require ledger access")
    try:
        rule = service.create(payload, created_by_id=current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return CategorizationRuleReadV1.model_validate(rule)


@router.patch(
    "/workspaces/{workspace_id}/categorization-rules/{rule_id}",
    response_model=CategorizationRuleReadV1,
)
def update_rule(
    workspace_id: int,
    rule_id: int,
    payload: CategorizationRuleUpdateV1,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> CategorizationRuleReadV1:
    service, can_manage = _service(workspace_id, session, current_user)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Categorization rules require ledger access")
    try:
        rule = service.update(rule_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return CategorizationRuleReadV1.model_validate(rule)


@router.get(
    "/workspaces/{workspace_id}/categorization-rules/suggest",
    response_model=CategorizationSuggestionV1,
)
def suggest_rule(
    workspace_id: int,
    description: str,
    kind: CategorizationRuleKind,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> CategorizationSuggestionV1:
    service, _can_manage = _service(workspace_id, session, current_user)
    rule = service.suggest(description, kind)
    return CategorizationSuggestionV1(
        matched=rule is not None,
        rule=(CategorizationRuleReadV1.model_validate(rule) if rule is not None else None),
    )
