"""Progressive workspace module defaults, dependencies, and persistence."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from sqlmodel import Session, select

from ..models.models import AccountingModule, Organization, WorkspaceModule, WorkspaceProfile

MODULE_DEPENDENCIES: dict[AccountingModule, frozenset[AccountingModule]] = {
    AccountingModule.CORE: frozenset(),
    AccountingModule.BOOKKEEPING: frozenset({AccountingModule.CORE}),
    AccountingModule.REPORTING: frozenset({AccountingModule.CORE}),
    AccountingModule.BUDGETING: frozenset({AccountingModule.REPORTING}),
    AccountingModule.RECONCILIATION: frozenset({AccountingModule.BOOKKEEPING, AccountingModule.REPORTING}),
    AccountingModule.AR_AP: frozenset({AccountingModule.BOOKKEEPING, AccountingModule.REPORTING}),
    AccountingModule.CLOSE: frozenset(
        {AccountingModule.BOOKKEEPING, AccountingModule.REPORTING, AccountingModule.RECONCILIATION}
    ),
    AccountingModule.ANALYTICS: frozenset({AccountingModule.REPORTING}),
    AccountingModule.INTEGRATIONS: frozenset({AccountingModule.CORE}),
    AccountingModule.ADMINISTRATION: frozenset({AccountingModule.CORE}),
}

PROFILE_DEFAULTS: dict[WorkspaceProfile, frozenset[AccountingModule]] = {
    WorkspaceProfile.PERSONAL: frozenset(
        {
            AccountingModule.CORE,
            AccountingModule.BOOKKEEPING,
            AccountingModule.REPORTING,
            AccountingModule.BUDGETING,
            AccountingModule.RECONCILIATION,
        }
    ),
    WorkspaceProfile.BUSINESS: frozenset(
        {
            AccountingModule.CORE,
            AccountingModule.BOOKKEEPING,
            AccountingModule.REPORTING,
            AccountingModule.BUDGETING,
            AccountingModule.RECONCILIATION,
            AccountingModule.INTEGRATIONS,
        }
    ),
    WorkspaceProfile.ORGANIZATION: frozenset(AccountingModule),
}


def _overrides(session: Session, organization_id: int) -> dict[AccountingModule, WorkspaceModule]:
    statement = select(WorkspaceModule).where(WorkspaceModule.organization_id == organization_id)
    return {row.module_key: row for row in session.exec(statement)}


def effective_module_state(
    session: Session,
    organization: Organization,
) -> dict[AccountingModule, tuple[bool, Literal["profile", "override"]]]:
    """Return effective enablement and provenance for every module."""

    rows = _overrides(session, int(organization.id or 0))
    defaults = PROFILE_DEFAULTS[organization.profile]
    state: dict[AccountingModule, tuple[bool, Literal["profile", "override"]]] = {}
    for module in AccountingModule:
        row = rows.get(module)
        if row is not None:
            state[module] = (bool(row.enabled), "override")
        else:
            state[module] = (module in defaults, "profile")
    state[AccountingModule.CORE] = (True, state[AccountingModule.CORE][1])
    return state


def set_module_enabled(
    session: Session,
    organization: Organization,
    module: AccountingModule,
    enabled: bool,
    *,
    updated_by_id: int | None,
) -> dict[AccountingModule, tuple[bool, Literal["profile", "override"]]]:
    """Persist one override after validating dependencies/dependents."""

    if organization.id is None:
        raise ValueError("workspace missing identifier")
    if module is AccountingModule.CORE and not enabled:
        raise ValueError("CORE module cannot be disabled")

    state = effective_module_state(session, organization)
    proposed = {key: value[0] for key, value in state.items()}
    proposed[module] = enabled

    if enabled:
        missing = sorted(dep.value for dep in MODULE_DEPENDENCIES[module] if not proposed.get(dep, False))
        if missing:
            raise ValueError(f"Cannot enable {module.value}; enable dependencies first: {', '.join(missing)}")
    else:
        dependents = sorted(
            candidate.value
            for candidate, dependencies in MODULE_DEPENDENCIES.items()
            if module in dependencies and proposed.get(candidate, False)
        )
        if dependents:
            raise ValueError(f"Cannot disable {module.value}; enabled modules depend on it: {', '.join(dependents)}")

    statement = select(WorkspaceModule).where(
        WorkspaceModule.organization_id == organization.id,
        WorkspaceModule.module_key == module,
    )
    row = session.exec(statement).one_or_none()
    if row is None:
        row = WorkspaceModule(
            organization_id=organization.id,
            module_key=module,
            enabled=enabled,
            updated_by_id=updated_by_id,
        )
    else:
        row.enabled = enabled
        row.updated_by_id = updated_by_id
        row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    return effective_module_state(session, organization)


def require_module(session: Session, organization: Organization, module: AccountingModule) -> None:
    """Fail clearly when a requested optional module is disabled."""

    if not effective_module_state(session, organization)[module][0]:
        raise ValueError(f"Module {module.value} is disabled for this workspace")
