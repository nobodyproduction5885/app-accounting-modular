from __future__ import annotations

from apps.web.close_guidance import build_close_guidance


def _blocker(code: str, category: str, action: str = "Server action") -> dict[str, str]:
    return {
        "code": code,
        "category": category,
        "message": f"{code} remains open.",
        "recommended_action": action,
    }


def test_guidance_prioritizes_ledger_activity_before_downstream_controls() -> None:
    readiness = {
        "blockers": [
            _blocker("REQUIRED_ATTESTATIONS_INCOMPLETE", "checklist"),
            _blocker("MATERIAL_VARIANCES_UNRESOLVED", "variance_review"),
            _blocker("STAGED_ITEMS_UNRESOLVED", "workflow", "Review staged journals."),
        ]
    }

    guidance = build_close_guidance(readiness, {"status": "IN_PROGRESS"})

    assert guidance is not None
    assert guidance.code == "STAGED_ITEMS_UNRESOLVED"
    assert guidance.role == "Preparer / ledger manager"
    assert guidance.location == "Overview"
    assert guidance.control == "Process next staged journal"
    assert guidance.server_action == "Review staged journals."
    assert guidance.note is not None and "stale reconciliations" in guidance.note


def test_reconciliation_guidance_makes_independent_handoff_explicit() -> None:
    guidance = build_close_guidance(
        {"blockers": [_blocker("RECONCILIATIONS_INCOMPLETE", "reconciliations")]},
        {"status": "IN_PROGRESS"},
    )

    assert guidance is not None
    assert guidance.location == "Reconciliations"
    assert "Reviewer" in guidance.role and "different ledger manager" in guidance.role
    assert "Approve independently" in guidance.control
    assert guidance.note is not None and "cannot provide final approval" in guidance.note


def test_journal_guidance_explains_expected_self_approval_rejection() -> None:
    guidance = build_close_guidance(
        {"blockers": [_blocker("JOURNAL_APPROVALS_INCOMPLETE", "journal_approvals")]},
        {"status": "IN_PROGRESS"},
    )

    assert guidance is not None
    assert guidance.location == "Journal approvals"
    assert "requestor" in guidance.role
    assert guidance.note is not None and "intentional" in guidance.note


def test_unknown_blocker_preserves_server_action_and_uses_category_location() -> None:
    guidance = build_close_guidance(
        {"blockers": [_blocker("NEW_VARIANCE_CONTROL", "variance_review", "Follow the server instruction.")]},
        {"status": "IN_PROGRESS"},
    )

    assert guidance is not None
    assert guidance.server_action == "Follow the server instruction."
    assert guidance.control == "Follow the server instruction."
    assert guidance.location == "Variance review"
    assert "server should remove this blocker" in guidance.expected


def test_no_blockers_guides_ready_and_final_close_transitions() -> None:
    ready = build_close_guidance({"blockers": []}, {"status": "IN_PROGRESS"})
    final = build_close_guidance({"blockers": []}, {"status": "READY_FOR_APPROVAL"})

    assert ready is not None and ready.control == "Mark ready for approval"
    assert ready.role == "Preparer / ledger manager"
    assert final is not None and final.control == "Close accounting period"
    assert final.role == "Organization administrator"


def test_closed_cycle_has_no_required_guidance() -> None:
    assert build_close_guidance({"blockers": []}, {"status": "CLOSED"}) is None
