"""Workspace onboarding and starter chart-of-accounts provisioning."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from sqlmodel import Session

from ..models.models import Account, AccountType, ArApSettings, Membership, Organization, User, WorkspaceProfile

StarterAccount = tuple[str, str, AccountType]

_PERSONAL_ACCOUNTS: Final[tuple[StarterAccount, ...]] = (
    ("1000", "Cash", AccountType.ASSET),
    ("1100", "Bank", AccountType.ASSET),
    ("2000", "Credit Card", AccountType.LIABILITY),
    ("3000", "Opening Equity", AccountType.EQUITY),
    ("4000", "Income", AccountType.REVENUE),
    ("5000", "General Expense", AccountType.EXPENSE),
)

_BUSINESS_ACCOUNTS: Final[tuple[StarterAccount, ...]] = (
    ("1000", "Cash", AccountType.ASSET),
    ("1100", "Accounts Receivable", AccountType.ASSET),
    ("1200", "Other Current Assets", AccountType.ASSET),
    ("2000", "Accounts Payable", AccountType.LIABILITY),
    ("2100", "Credit Card", AccountType.LIABILITY),
    ("3000", "Owner Equity", AccountType.EQUITY),
    ("4000", "Revenue", AccountType.REVENUE),
    ("5000", "Cost of Sales", AccountType.EXPENSE),
    ("6000", "Operating Expenses", AccountType.EXPENSE),
)

STARTER_CHARTS: Final[dict[WorkspaceProfile, tuple[StarterAccount, ...]]] = {
    WorkspaceProfile.PERSONAL: _PERSONAL_ACCOUNTS,
    WorkspaceProfile.BUSINESS: _BUSINESS_ACCOUNTS,
    WorkspaceProfile.ORGANIZATION: _BUSINESS_ACCOUNTS,
}


def create_workspace(
    session: Session,
    owner: User,
    *,
    name: str,
    profile: WorkspaceProfile,
    base_currency: str,
    fiscal_year_start_month: int,
    timezone: str,
    locale: str,
    create_starter_accounts: bool = True,
) -> Organization:
    """Create one workspace, owner membership, and optional starter accounts atomically."""

    if owner.id is None:
        raise ValueError("owner user is missing identifier")
    now = datetime.now(UTC)
    workspace = Organization(
        name=name.strip(),
        profile=profile,
        base_currency=base_currency.strip().upper(),
        fiscal_year_start_month=fiscal_year_start_month,
        timezone=timezone.strip(),
        locale=locale.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(workspace)
    try:
        session.flush()
        if workspace.id is None:
            raise ValueError("workspace missing identifier after flush")
        session.add(
            Membership(
                user_id=owner.id,
                organization_id=workspace.id,
                is_admin=True,
                can_manage_ledger=True,
                can_manage_fx=True,
                can_manage_market=True,
                can_manage_tax=True,
            )
        )
        if create_starter_accounts:
            accounts: dict[str, Account] = {}
            for code, account_name, account_type in STARTER_CHARTS[profile]:
                account = Account(
                    organization_id=workspace.id,
                    name=account_name,
                    code=code,
                    type=account_type,
                    currency=workspace.base_currency,
                )
                session.add(account)
                accounts[code] = account
            session.flush()
            if profile in (WorkspaceProfile.BUSINESS, WorkspaceProfile.ORGANIZATION):
                session.add(
                    ArApSettings(
                        organization_id=workspace.id,
                        receivable_account_id=accounts["1100"].id,
                        payable_account_id=accounts["2000"].id,
                        default_cash_account_id=accounts["1000"].id,
                        updated_by_id=owner.id,
                    )
                )
        session.commit()
        session.refresh(workspace)
    except Exception:
        session.rollback()
        raise
    return workspace
