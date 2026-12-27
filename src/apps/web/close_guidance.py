"""Pure presentation guidance for the accountant close workspace."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class CloseGuidance:
    """One server-backed next step with human workflow context."""

    code: str
    role: str
    location: str
    control: str
    server_action: str
    reason: str
    expected: str
    note: str | None = None


_CODE_PRIORITY = {
    "CYCLE_NOT_STARTED": 0,
    "STAGED_ITEMS_UNRESOLVED": 10,
    "TRIAL_BALANCE_UNBALANCED": 20,
    "RECONCILIATION_SCOPE_UNDEFINED": 30,
    "RECONCILIATIONS_STALE": 40,
    "RECONCILIATIONS_INCOMPLETE": 40,
    "VARIANCE_REVIEW_NOT_RUN": 50,
    "VARIANCE_REVIEW_STALE": 50,
    "MATERIAL_VARIANCES_UNRESOLVED": 50,
    "JOURNAL_APPROVALS_INCOMPLETE": 60,
    "REQUIRED_ATTESTATIONS_INCOMPLETE": 70,
    "CLOSE_EVIDENCE_NOT_CURRENT": 80,
}

_CODE_CONTEXT: dict[str, tuple[str, str, str, str, str | None]] = {
    "CYCLE_NOT_STARTED": (
        "Preparer / ledger manager",
        "Overview",
        "Start close cycle",
        "The cycle enters active close work and readiness is recalculated.",
        None,
    ),
    "STAGED_ITEMS_UNRESOLVED": (
        "Preparer / ledger manager",
        "Overview",
        "Process next staged journal",
        "The staged journal is resolved and readiness is recalculated against the updated ledger.",
        "Resolve staged journals before downstream controls because new ledger activity can stale reconciliations, "
        "variance reviews, and evidence.",
    ),
    "TRIAL_BALANCE_UNBALANCED": (
        "Preparer / ledger manager",
        "Ledger workflow",
        "Correct the ledger imbalance",
        "The trial balance becomes balanced and this blocker clears on the next readiness refresh.",
        None,
    ),
    "RECONCILIATION_SCOPE_UNDEFINED": (
        "Organization administrator",
        "Close policy / cycle setup",
        "Define the required reconciliation scope",
        "The close policy identifies the balance-sheet accounts that must be reconciled.",
        None,
    ),
    "RECONCILIATIONS_STALE": (
        "Preparer, then Reviewer (different ledger manager)",
        "Reconciliations",
        "Prepare reconciliation, then Approve independently",
        "Each required reconciliation matches the current ledger revision and has independent approval.",
        "The user who prepares a reconciliation cannot provide final approval. A self-approval rejection is an "
        "intentional separation-of-duties control.",
    ),
    "RECONCILIATIONS_INCOMPLETE": (
        "Preparer, then Reviewer (different ledger manager)",
        "Reconciliations",
        "Prepare reconciliation, then Approve independently",
        "Each required account is reconciled and independently approved.",
        "The user who prepares a reconciliation cannot provide final approval. A self-approval rejection is an "
        "intentional separation-of-duties control.",
    ),
    "VARIANCE_REVIEW_NOT_RUN": (
        "Preparer / ledger manager",
        "Variance review",
        "Generate variance reviews",
        "A current period-scoped variance run exists and readiness can evaluate material rows.",
        None,
    ),
    "VARIANCE_REVIEW_STALE": (
        "Preparer / ledger manager",
        "Variance review",
        "Generate variance reviews",
        "The variance run reflects the current ledger revision.",
        None,
    ),
    "MATERIAL_VARIANCES_UNRESOLVED": (
        "Reviewer / ledger manager",
        "Variance review",
        "Record disposition",
        "Every current material variance has a disposition and reviewer note.",
        None,
    ),
    "JOURNAL_APPROVALS_INCOMPLETE": (
        "Reviewer / different ledger manager than the requestor",
        "Journal approvals",
        "Record independent decision",
        "Each required journal approval request is resolved by an independent actor.",
        "A requestor cannot approve their own journal request. That rejection is an intentional "
        "separation-of-duties control.",
    ),
    "REQUIRED_ATTESTATIONS_INCOMPLETE": (
        "Preparer / ledger manager",
        "Checklist",
        "Update task",
        "Every required manual attestation is complete with its supporting note.",
        None,
    ),
    "CLOSE_EVIDENCE_NOT_CURRENT": (
        "Preparer / ledger manager",
        "Evidence & close",
        "Generate draft evidence",
        "A current deterministic evidence bundle is recorded for the latest close state.",
        None,
    ),
}

_CATEGORY_CONTEXT = {
    "workflow": ("Ledger manager", "Overview"),
    "ledger": ("Ledger manager", "Ledger workflow"),
    "reconciliations": ("Ledger manager", "Reconciliations"),
    "variance_review": ("Ledger manager / reviewer", "Variance review"),
    "journal_approvals": ("Independent ledger manager", "Journal approvals"),
    "checklist": ("Accountant / ledger manager", "Checklist"),
    "evidence": ("Ledger manager", "Evidence & close"),
    "lifecycle": ("Ledger manager", "Overview"),
}


def _blocker_priority(blocker: Mapping[str, Any]) -> tuple[int, str]:
    code = str(blocker.get("code") or "")
    return (_CODE_PRIORITY.get(code, 500), code)


def build_close_guidance(
    readiness: Mapping[str, Any],
    cycle: Mapping[str, Any],
) -> CloseGuidance | None:
    """Return the next human step while keeping server blockers authoritative."""

    blockers = [item for item in readiness.get("blockers", []) if isinstance(item, Mapping)]
    if blockers:
        blocker = min(blockers, key=_blocker_priority)
        code = str(blocker.get("code") or "UNKNOWN_BLOCKER")
        category = str(blocker.get("category") or "")
        context = _CODE_CONTEXT.get(code)
        if context is None:
            role, location = _CATEGORY_CONTEXT.get(category, ("Ledger manager", "Overview"))
            control = str(blocker.get("recommended_action") or "Resolve this control")
            expected = "Refresh readiness after the requirement is satisfied; the server should remove this blocker."
            note = None
        else:
            role, location, control, expected, note = context
        return CloseGuidance(
            code=code,
            role=role,
            location=location,
            control=control,
            server_action=str(blocker.get("recommended_action") or control),
            reason=str(blocker.get("message") or "This server-derived close control remains open."),
            expected=expected,
            note=note,
        )

    status = str(cycle.get("status") or readiness.get("state") or "")
    if status == "DRAFT":
        return CloseGuidance(
            code="CYCLE_NOT_STARTED",
            role="Preparer / ledger manager",
            location="Overview",
            control="Start close cycle",
            server_action="Start the close cycle.",
            reason="The selected close cycle is still a draft.",
            expected="The cycle enters active close work and readiness is recalculated.",
        )
    if status in {"IN_PROGRESS", "BLOCKED"}:
        return CloseGuidance(
            code="READY_TRANSITION",
            role="Preparer / ledger manager",
            location="Overview",
            control="Mark ready for approval",
            server_action="Mark the cycle ready for approval.",
            reason="No server-derived blockers remain.",
            expected="Posting freezes and the cycle moves to READY_FOR_APPROVAL.",
        )
    if status == "READY_FOR_APPROVAL":
        return CloseGuidance(
            code="FINAL_CLOSE",
            role="Organization administrator",
            location="Evidence & close",
            control="Close accounting period",
            server_action="Close the accounting period.",
            reason="All server-derived blockers are resolved and current final evidence is available.",
            expected="The close cycle and accounting period become CLOSED atomically.",
        )
    if status == "CANCELLED":
        return CloseGuidance(
            code="RESTART_CANCELLED",
            role="Organization administrator",
            location="Overview",
            control="Restart cancelled cycle",
            server_action="Restart the cancelled cycle only if close work should resume.",
            reason="The selected close cycle is cancelled.",
            expected="The cycle returns to active close work while preserving its audit history.",
        )
    return None
