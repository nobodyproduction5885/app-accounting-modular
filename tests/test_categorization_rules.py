from __future__ import annotations

from apps.api.categorization_schemas import CategorizationRuleCreateV1
from apps.api.models.models import CategorizationRuleKind, Organization, WorkspaceProfile
from apps.api.services.categorization_rule_service import CategorizationRuleService
from apps.api.services.ledger_service import LedgerService
from sqlmodel import Session, SQLModel, create_engine


def test_rules_are_deterministic_and_priority_ordered() -> None:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        workspace = Organization(name="Rules", profile=WorkspaceProfile.PERSONAL)
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        ledger = LedgerService(session, organization_id=workspace.id)
        groceries = ledger.create_account("Groceries", "EXPENSE", "5001")
        fuel = ledger.create_account("Fuel", "EXPENSE", "5002")
        service = CategorizationRuleService(session, workspace)

        service.create(
            CategorizationRuleCreateV1(
                name="Generic Shell",
                kind=CategorizationRuleKind.EXPENSE,
                contains_text="shell",
                account_id=fuel.id,
                priority=200,
            ),
            created_by_id=None,
        )
        service.create(
            CategorizationRuleCreateV1(
                name="Shell Grocery",
                kind=CategorizationRuleKind.EXPENSE,
                contains_text="shell market",
                account_id=groceries.id,
                priority=100,
            ),
            created_by_id=None,
        )

        matched = service.suggest("SHELL MARKET #42", CategorizationRuleKind.EXPENSE)
        assert matched is not None
        assert matched.account_id == groceries.id
