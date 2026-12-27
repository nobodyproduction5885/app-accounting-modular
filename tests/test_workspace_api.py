from __future__ import annotations

from apps.api import db
from apps.api.models.models import Membership, Organization, User, WorkspaceProfile
from apps.api.security import get_password_hash
from fastapi.testclient import TestClient
from sqlmodel import Session


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_workspace_settings_are_member_readable_and_admin_mutable(client: TestClient) -> None:
    with Session(db.engine, expire_on_commit=False) as session:
        workspace = Organization(name="Books", profile=WorkspaceProfile.BUSINESS)
        admin = User(email="workspace-admin@example.test", password_hash=get_password_hash("password-123"))
        member = User(email="workspace-member@example.test", password_hash=get_password_hash("password-123"))
        session.add_all([workspace, admin, member])
        session.commit()
        session.refresh(workspace)
        session.refresh(admin)
        session.refresh(member)
        session.add_all(
            [
                Membership(user_id=admin.id, organization_id=workspace.id, is_admin=True),
                Membership(user_id=member.id, organization_id=workspace.id),
            ]
        )
        session.commit()
        workspace_id = workspace.id

    admin_headers = _login(client, "workspace-admin@example.test", "password-123")
    member_headers = _login(client, "workspace-member@example.test", "password-123")

    response = client.get(f"/workspaces/{workspace_id}", headers=member_headers)
    assert response.status_code == 200
    assert response.json()["profile"] == "BUSINESS"

    denied = client.patch(
        f"/workspaces/{workspace_id}",
        headers=member_headers,
        json={"profile": "PERSONAL"},
    )
    assert denied.status_code == 403

    updated = client.patch(
        f"/workspaces/{workspace_id}",
        headers=admin_headers,
        json={
            "profile": "ORGANIZATION",
            "base_currency": "eur",
            "fiscal_year_start_month": 7,
            "timezone": "America/Chicago",
            "locale": "en-US",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["profile"] == "ORGANIZATION"
    assert updated.json()["base_currency"] == "EUR"
    assert updated.json()["fiscal_year_start_month"] == 7
