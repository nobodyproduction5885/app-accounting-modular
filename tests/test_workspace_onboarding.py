from __future__ import annotations

from apps.api.models.models import Account, Membership, User, WorkspaceProfile
from apps.api.security import get_password_hash
from apps.api.services.workspace_onboarding_service import STARTER_CHARTS, create_workspace
from sqlmodel import Session, SQLModel, create_engine, select


def test_create_workspace_provisions_owner_and_profile_chart() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        owner = User(email="owner@example.test", password_hash=get_password_hash("safe-password"))
        session.add(owner)
        session.commit()
        session.refresh(owner)

        workspace = create_workspace(
            session,
            owner,
            name="My Business",
            profile=WorkspaceProfile.BUSINESS,
            base_currency="usd",
            fiscal_year_start_month=1,
            timezone="America/Chicago",
            locale="en-US",
        )

        membership = session.exec(
            select(Membership).where(
                Membership.user_id == owner.id,
                Membership.organization_id == workspace.id,
            )
        ).one()
        accounts = list(session.exec(select(Account).where(Account.organization_id == workspace.id)))

        assert membership.is_admin is True
        assert membership.can_manage_ledger is True
        assert workspace.base_currency == "USD"
        assert len(accounts) == len(STARTER_CHARTS[WorkspaceProfile.BUSINESS])
        assert {account.code for account in accounts} >= {"1000", "2000", "3000", "4000", "6000"}
