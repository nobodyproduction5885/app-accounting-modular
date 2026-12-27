from __future__ import annotations

import pytest
from apps.api.models.models import AccountingModule, Organization, WorkspaceProfile
from apps.api.services.workspace_module_service import (
    PROFILE_DEFAULTS,
    effective_module_state,
    set_module_enabled,
)
from sqlmodel import Session, SQLModel, create_engine


@pytest.fixture()
def session() -> Session:
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as value:
        yield value
    engine.dispose()


@pytest.mark.parametrize("profile", list(WorkspaceProfile))
def test_profile_defaults_always_include_core(profile: WorkspaceProfile) -> None:
    assert AccountingModule.CORE in PROFILE_DEFAULTS[profile]


def test_personal_profile_hides_enterprise_modules_by_default(session: Session) -> None:
    workspace = Organization(name="Personal", profile=WorkspaceProfile.PERSONAL)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)

    state = effective_module_state(session, workspace)
    assert state[AccountingModule.CORE][0] is True
    assert state[AccountingModule.BOOKKEEPING][0] is True
    assert state[AccountingModule.REPORTING][0] is True
    assert state[AccountingModule.CLOSE][0] is False
    assert state[AccountingModule.ADMINISTRATION][0] is False


def test_module_enablement_enforces_dependencies(session: Session) -> None:
    workspace = Organization(name="Personal", profile=WorkspaceProfile.PERSONAL)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)

    state = set_module_enabled(
        session,
        workspace,
        AccountingModule.RECONCILIATION,
        False,
        updated_by_id=None,
    )
    assert state[AccountingModule.RECONCILIATION] == (False, "override")

    with pytest.raises(ValueError, match="dependencies"):
        set_module_enabled(
            session,
            workspace,
            AccountingModule.CLOSE,
            True,
            updated_by_id=None,
        )


def test_core_cannot_be_disabled(session: Session) -> None:
    workspace = Organization(name="Business", profile=WorkspaceProfile.BUSINESS)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)

    with pytest.raises(ValueError, match="CORE module cannot be disabled"):
        set_module_enabled(
            session,
            workspace,
            AccountingModule.CORE,
            False,
            updated_by_id=None,
        )


def test_override_persists(session: Session) -> None:
    workspace = Organization(name="Business", profile=WorkspaceProfile.BUSINESS)
    session.add(workspace)
    session.commit()
    session.refresh(workspace)

    state = set_module_enabled(
        session,
        workspace,
        AccountingModule.ANALYTICS,
        True,
        updated_by_id=None,
    )
    assert state[AccountingModule.ANALYTICS] == (True, "override")
