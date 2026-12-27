"""One-time empty-database bootstrap for the first local owner."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..db import get_session
from ..models.models import Organization, User
from ..product_schemas import BootstrapOwnerV1, BootstrapResultV1, WorkspaceSummaryV1
from ..security import get_password_hash
from ..services.workspace_onboarding_service import create_workspace

router = APIRouter(prefix="/api/v1", tags=["product-v1-bootstrap"])


@router.post("/bootstrap", response_model=BootstrapResultV1, status_code=201)
def bootstrap_owner(
    payload: BootstrapOwnerV1,
    session: Session = Depends(get_session),
) -> BootstrapResultV1:
    """Create the first owner/workspace only when the database is completely empty."""

    if session.exec(select(User.id).limit(1)).first() is not None:
        raise HTTPException(status_code=409, detail="Bootstrap is disabled after the first user exists")
    if session.exec(select(Organization.id).limit(1)).first() is not None:
        raise HTTPException(status_code=409, detail="Bootstrap is disabled after the first workspace exists")

    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="A valid owner email address is required")

    owner = User(
        email=email,
        password_hash=get_password_hash(payload.password),
        name=payload.name.strip() if payload.name else None,
        is_active=True,
    )
    session.add(owner)
    try:
        session.flush()
        workspace = create_workspace(
            session,
            owner,
            name=payload.workspace.name,
            profile=payload.workspace.profile,
            base_currency=payload.workspace.base_currency,
            fiscal_year_start_month=payload.workspace.fiscal_year_start_month,
            timezone=payload.workspace.timezone,
            locale=payload.workspace.locale,
            create_starter_accounts=payload.workspace.create_starter_accounts,
        )
    except Exception:
        session.rollback()
        raise
    if owner.id is None:
        raise HTTPException(status_code=500, detail="Owner bootstrap did not persist an identifier")
    return BootstrapResultV1(
        user_id=owner.id,
        email=owner.email,
        workspace=WorkspaceSummaryV1.model_validate(workspace),
    )
