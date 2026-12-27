"""Accounting workspace settings endpoints."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from ..db import get_session
from ..models.models import AccountingModule, Organization, User
from ..schemas import WorkspaceModuleRead, WorkspaceModuleUpdate, WorkspaceRead, WorkspaceSettingsUpdate
from ..security import get_current_organization, get_current_user
from ..services.workspace_module_service import MODULE_DEPENDENCIES, effective_module_state, set_module_enabled

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("/{organization_id}", response_model=WorkspaceRead)
def get_workspace(
    organization_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceRead:
    """Return settings for a workspace visible to the current member."""

    context = get_current_organization(
        organization_id=organization_id,
        session=session,
        current_user=current_user,
    )
    return WorkspaceRead.model_validate(context.organization)


@router.patch("/{organization_id}", response_model=WorkspaceRead)
def update_workspace(
    organization_id: int,
    payload: WorkspaceSettingsUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceRead:
    """Update progressive workspace settings; administrator only."""

    context = get_current_organization(
        organization_id=organization_id,
        session=session,
        current_user=current_user,
    )
    if not context.membership.is_admin:
        raise HTTPException(status_code=403, detail="Workspace settings require administrator access")

    organization: Organization = context.organization
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in updates.items():
        setattr(organization, key, value)
    organization.updated_at = datetime.now(UTC)
    session.add(organization)
    session.commit()
    session.refresh(organization)
    return WorkspaceRead.model_validate(organization)


@router.get("/{organization_id}/modules", response_model=list[WorkspaceModuleRead])
def list_workspace_modules(
    organization_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceModuleRead]:
    """Return effective progressive module state for the workspace."""

    context = get_current_organization(
        organization_id=organization_id,
        session=session,
        current_user=current_user,
    )
    state = effective_module_state(session, context.organization)
    return [
        WorkspaceModuleRead(
            module=module,
            enabled=state[module][0],
            source=state[module][1],
            dependencies=sorted(MODULE_DEPENDENCIES[module], key=lambda item: item.value),
        )
        for module in AccountingModule
    ]


@router.patch("/{organization_id}/modules", response_model=list[WorkspaceModuleRead])
def update_workspace_module(
    organization_id: int,
    payload: WorkspaceModuleUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceModuleRead]:
    """Persist one module override; administrator only."""

    context = get_current_organization(
        organization_id=organization_id,
        session=session,
        current_user=current_user,
    )
    if not context.membership.is_admin:
        raise HTTPException(status_code=403, detail="Workspace modules require administrator access")
    try:
        state = set_module_enabled(
            session,
            context.organization,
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
