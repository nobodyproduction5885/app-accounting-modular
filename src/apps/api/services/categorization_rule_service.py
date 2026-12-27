"""Deterministic tenant-scoped transaction categorization rules."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlmodel import Session, select

from ..categorization_schemas import CategorizationRuleCreateV1, CategorizationRuleUpdateV1
from ..models.models import (
    Account,
    AccountType,
    CategorizationRule,
    CategorizationRuleKind,
    Organization,
)


class CategorizationRuleService:
    def __init__(self, session: Session, organization: Organization):
        if organization.id is None:
            raise ValueError("workspace missing identifier")
        self.session = session
        self.organization_id = organization.id

    def list(self, *, include_inactive: bool = False) -> list[CategorizationRule]:
        statement = select(CategorizationRule).where(CategorizationRule.organization_id == self.organization_id)
        if not include_inactive:
            statement = statement.where(CategorizationRule.is_active == True)  # noqa: E712
        return list(
            self.session.exec(
                statement.order_by(
                    CategorizationRule.priority,  # type: ignore[arg-type]
                    CategorizationRule.id,  # type: ignore[arg-type]
                )
            )
        )

    def create(
        self,
        payload: CategorizationRuleCreateV1,
        *,
        created_by_id: int | None,
    ) -> CategorizationRule:
        account = self._validate_account(payload.account_id, payload.kind)
        phrase = payload.contains_text.casefold()
        existing = self.session.exec(
            select(CategorizationRule).where(
                CategorizationRule.organization_id == self.organization_id,
                CategorizationRule.kind == payload.kind,
                CategorizationRule.contains_text == phrase,
            )
        ).one_or_none()
        if existing is not None:
            raise ValueError("A rule with this match text already exists for the category kind")
        rule = CategorizationRule(
            organization_id=self.organization_id,
            name=payload.name,
            kind=payload.kind,
            contains_text=phrase,
            account_id=account.id,
            priority=payload.priority,
            created_by_id=created_by_id,
        )
        self.session.add(rule)
        self.session.commit()
        self.session.refresh(rule)
        return rule

    def update(
        self,
        rule_id: int,
        payload: CategorizationRuleUpdateV1,
    ) -> CategorizationRule:
        rule = self.require(rule_id)
        updates = payload.model_dump(exclude_unset=True, exclude_none=True)
        if "account_id" in updates:
            account = self._validate_account(int(updates["account_id"]), rule.kind)
            if account.id is None:
                raise ValueError("Categorization account missing identifier")
            rule.account_id = account.id
        if "name" in updates:
            rule.name = str(updates["name"]).strip()
        if "priority" in updates:
            rule.priority = int(updates["priority"])
        if "is_active" in updates:
            rule.is_active = bool(updates["is_active"])
        rule.updated_at = datetime.now(UTC)
        self.session.add(rule)
        self.session.commit()
        self.session.refresh(rule)
        return rule

    def suggest(
        self,
        description: str,
        kind: CategorizationRuleKind,
    ) -> CategorizationRule | None:
        normalized = description.strip().casefold()
        if not normalized:
            return None
        for rule in self.list():
            if rule.kind == kind and rule.contains_text in normalized:
                return rule
        return None

    def require(self, rule_id: int) -> CategorizationRule:
        rule = self.session.get(CategorizationRule, rule_id)
        if rule is None or rule.organization_id != self.organization_id:
            raise ValueError("Categorization rule not found for workspace")
        return rule

    def _validate_account(
        self,
        account_id: int,
        kind: CategorizationRuleKind,
    ) -> Account:
        account = self.session.get(Account, account_id)
        if account is None or account.organization_id != self.organization_id or not account.is_active:
            raise ValueError("Categorization account not found or inactive")
        expected = AccountType.EXPENSE if kind == CategorizationRuleKind.EXPENSE else AccountType.REVENUE
        if account.type != expected:
            raise ValueError(f"{kind.value.title()} rules require an {expected.value} account")
        return account
