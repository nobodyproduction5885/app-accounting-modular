from __future__ import annotations

import pytest

pytest.importorskip("streamlit", reason="streamlit dependencies not available")
from streamlit.testing.v1 import AppTest  # type: ignore[import-not-found]


def _guidance_app() -> None:
    import streamlit as st
    from apps.web.api_session import AUTH_EMAIL_KEY
    from apps.web.close_workspace import _render_guided_next_action

    st.session_state[AUTH_EMAIL_KEY] = "close-preparer@example.test"
    _render_guided_next_action(
        {
            "blocker_count": 3,
            "blockers": [
                {
                    "code": "REQUIRED_ATTESTATIONS_INCOMPLETE",
                    "category": "checklist",
                    "message": "One attestation remains.",
                    "recommended_action": "Complete the required accountant attestations.",
                },
                {
                    "code": "MATERIAL_VARIANCES_UNRESOLVED",
                    "category": "variance_review",
                    "message": "Two material variances remain.",
                    "recommended_action": "Record dispositions.",
                },
                {
                    "code": "STAGED_ITEMS_UNRESOLVED",
                    "category": "workflow",
                    "message": "One staged journal remains.",
                    "recommended_action": "Review staged journals.",
                },
            ],
        },
        {"status": "IN_PROGRESS"},
    )


def test_guided_next_action_is_prominent_role_aware_and_sequenced() -> None:
    app = AppTest.from_function(_guidance_app)
    app.run(timeout=20)

    assert not app.exception
    markdown = [str(item.value) for item in app.markdown]
    captions = [str(item.value) for item in app.caption]
    warnings = [str(item.value) for item in app.warning]

    assert any("Guided next step" in value for value in markdown)
    assert any("Review staged journals." in value for value in markdown)
    assert any("Required role: Preparer / ledger manager" in value for value in captions)
    assert any("3 server-derived blockers remain" in value for value in captions)
    assert any("stale reconciliations" in value for value in warnings)
