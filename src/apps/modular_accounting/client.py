"""Supported Python client for the versioned Modular Accounting product API."""

from __future__ import annotations

from types import TracebackType
from typing import Any, Self

import httpx


class ModularAccountingClient:
    """Small synchronous client for automation against the versioned product API."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        timeout: float = 15.0,
        access_token: str | None = None,
    ) -> None:
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self._access_token = access_token

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    @property
    def authenticated(self) -> bool:
        return bool(self._access_token)

    def login(self, email: str, password: str) -> dict[str, Any]:
        response = self._client.post("/auth/token", data={"username": email, "password": password})
        response.raise_for_status()
        payload = response.json()
        self._access_token = str(payload["access_token"])
        return payload

    def bootstrap(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/v1/bootstrap", json=payload, authenticated=False)

    def workspaces(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/workspaces")

    def create_workspace(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/v1/workspaces", json=payload)

    def workspace(self, workspace_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}")

    def update_workspace(self, workspace_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/api/v1/workspaces/{workspace_id}", json=payload)

    def modules(self, workspace_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/modules")

    def update_module(self, workspace_id: int, module: str, enabled: bool) -> list[dict[str, Any]]:
        return self._request(
            "PATCH",
            f"/api/v1/workspaces/{workspace_id}/modules",
            json={"module": module, "enabled": enabled},
        )

    def accounts(self, workspace_id: int, *, include_inactive: bool = False) -> list[dict[str, Any]]:
        value = "true" if include_inactive else "false"
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/accounts?include_inactive={value}")

    def create_account(self, workspace_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/accounts", json=payload)

    def transactions(self, workspace_id: int, *, limit: int = 100) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/transactions?limit={limit}")

    def post_transaction(self, workspace_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/v1/workspaces/{workspace_id}/transactions", json=payload)

    def preview_transaction_import(self, workspace_id: int, csv_text: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/workspaces/{workspace_id}/imports/transactions/preview",
            json={"csv_text": csv_text},
        )

    def commit_transaction_import(
        self,
        workspace_id: int,
        rows: list[dict[str, Any]],
        *,
        source: str = "python-client",
    ) -> list[dict[str, Any]]:
        return self._request(
            "POST",
            f"/api/v1/workspaces/{workspace_id}/imports/transactions/commit",
            json={"rows": rows, "source": source},
        )

    def income_statement(self, workspace_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/reports/income-statement")

    def balance_sheet(self, workspace_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/reports/balance-sheet")

    def trial_balance(self, workspace_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/reports/trial-balance")

    def cash_activity(self, workspace_id: int) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/reports/cash-activity")

    def budgets(self, workspace_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/budgets")

    def financial_accounts(self, workspace_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/financial-accounts")

    def contacts(self, workspace_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/contacts")

    def documents(self, workspace_id: int) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/v1/workspaces/{workspace_id}/documents")

    def _request(self, method: str, path: str, *, authenticated: bool = True, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}))
        if authenticated:
            if not self._access_token:
                raise RuntimeError("Authenticate with login() or provide access_token first")
            headers["Authorization"] = f"Bearer {self._access_token}"
        response = self._client.request(method, path, headers=headers, **kwargs)
        response.raise_for_status()
        if response.status_code == 204:
            return None
        return response.json()
