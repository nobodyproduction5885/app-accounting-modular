from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.api.models.models import Budget, BudgetLine, Organization, WorkspaceProfile
from sqlmodel import Session, SQLModel, create_engine, select


def test_budget_line_amount_is_decimal_safe() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Budget", profile=WorkspaceProfile.BUSINESS)
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        budget = Budget(
            organization_id=workspace.id,
            name="Plan",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            currency="USD",
        )
        session.add(budget)
        session.commit()
        session.refresh(budget)
        line = BudgetLine(
            budget_id=budget.id,
            account_id=1,
            period_start=date(2026, 1, 1),
            amount=Decimal("123.4567"),
        )
        session.add(line)
        session.commit()

        stored = session.exec(select(BudgetLine).where(BudgetLine.budget_id == budget.id)).one()
        assert stored.amount == Decimal("123.4567")
