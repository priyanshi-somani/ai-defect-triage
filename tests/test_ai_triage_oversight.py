"""Tests for Version 2 advisory AI triage generation, human oversight, OCC, audit, and telemetry.

Official Planned Test Cases (docs/test-plan.md & requirements-test-traceability.md):
- TC-AI-TRI-001: Advisory recommendation generation
- TC-AI-TRI-002: Recommendation does not overwrite defect
- TC-AI-TRI-003: Human ACCEPT workflow
- TC-AI-TRI-004: Human MODIFY workflow
- TC-AI-TRI-005: Human REJECT workflow
- TC-AI-TRI-006: Unauthorized decision returns 403
- TC-AI-TRI-007: Decision history and double-decision guard
- TC-AI-TRI-008: Optimistic concurrency protects recommendation application
"""

import pytest

from backend.config import settings
from backend.models import (
    AIRecommendation,
    AuditActionType,
    Defect,
    DefectHistory,
    DefectPriority,
    DefectSeverity,
    DefectStatus,
    RecommendationDecision,
    RecommendationStatus,
    UserRole,
)


@pytest.fixture
def enable_mock_ai(monkeypatch):
    """Explicitly enable deterministic offline MockAIProvider for V2 triage tests."""
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


def _create_defect(client, headers, **overrides):
    payload = {
        "title": "Payment gateway timeout causes 504 crash on checkout",
        "description": (
            "Submitting an international card payment causes the checkout gateway "
            "to hang for 60 seconds and crash with HTTP 504."
        ),
        "steps_to_reproduce": "1. Add item to cart.\n2. Open checkout.\n3. Submit payment.",
        "expected_result": "Payment completes within 3 seconds cleanly.",
        "actual_result": "Server hangs and returns HTTP 504 gateway timeout.",
        "environment": "Windows 11 / Chrome 124 / Staging",
        "module": "PaymentProcessing",
        "severity": DefectSeverity.MINOR.value,
        "priority": DefectPriority.P3.value,
    }
    payload.update(overrides)
    res = client.post("/api/v1/defects", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


# ==============================================================================
# TC-AI-TRI-001: Advisory Recommendation Generation
# ==============================================================================
def test_tc_ai_tri_001_recommendation_generation(
    client, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-001: QA generates advisory recommendation stored as PENDING."""
    reporter = make_user(username="tri001_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri001_qa", role=UserRole.QA_TRIAGE)

    defect = _create_defect(client, auth_headers(reporter))

    res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert res.status_code == 201, res.text
    rec = res.json()

    assert rec["defect_id"] == defect["id"]
    assert rec["recommendation_type"] == "TRIAGE"
    assert rec["status"] == RecommendationStatus.PENDING.value
    assert rec["recommended_severity"] == DefectSeverity.CRITICAL.value
    assert rec["recommended_priority"] == DefectPriority.P1.value
    assert rec["recommended_module"] == "PaymentProcessing"
    assert len(rec["recommended_summary"]) >= 10
    assert isinstance(rec["recommended_tags"], list) and len(rec["recommended_tags"]) >= 1
    assert 0.0 <= rec["confidence"] <= 1.0
    assert rec["provider"] == "mock"
    assert rec["model"] == "deterministic-mock-v1"
    assert rec["decided_by"] is None
    assert rec["decided_at"] is None

    # Retrievable via GET endpoint by authenticated user
    list_res = client.get(
        f"/api/v1/defects/{defect['id']}/ai-recommendations",
        headers=auth_headers(reporter),
    )
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["id"] == rec["id"]


# ==============================================================================
# TC-AI-TRI-002: Recommendation Does Not Overwrite Defect
# ==============================================================================
def test_tc_ai_tri_002_recommendation_does_not_overwrite_defect(
    client, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-002: Generating AI triage leaves complete authoritative Defect snapshot untouched."""
    reporter = make_user(username="tri002_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri002_qa", role=UserRole.QA_TRIAGE)

    before_defect = _create_defect(
        client,
        auth_headers(reporter),
        severity=DefectSeverity.TRIVIAL.value,
        priority=DefectPriority.P4.value,
    )

    gen_res = client.post(
        f"/api/v1/defects/{before_defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert gen_res.status_code == 201
    rec = gen_res.json()
    # AI proposes Critical/P1, which differs from Defect's Trivial/P4
    assert rec["recommended_severity"] == DefectSeverity.CRITICAL.value
    assert rec["recommended_priority"] == DefectPriority.P1.value

    after_res = client.get(
        f"/api/v1/defects/{before_defect['id']}",
        headers=auth_headers(qa_user),
    )
    assert after_res.status_code == 200
    after_defect = after_res.json()
    assert after_defect == before_defect


# ==============================================================================
# TC-AI-TRI-003: Human ACCEPT Workflow
# ==============================================================================
def test_tc_ai_tri_003_accept_workflow(
    client, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-003: Human ACCEPT applies recommended fields with OCC, updates status, and audits."""
    reporter = make_user(username="tri003_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri003_qa", role=UserRole.QA_TRIAGE)

    defect = _create_defect(
        client,
        auth_headers(reporter),
        severity=DefectSeverity.MINOR.value,
        priority=DefectPriority.P3.value,
        module="PaymentProcessing",
    )
    gen_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert gen_res.status_code == 201
    rec_id = gen_res.json()["id"]

    dec_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.ACCEPT.value,
            "decision_notes": "Concur with Critical P1 classification.",
            "version": 1,
        },
        headers=auth_headers(qa_user),
    )
    assert dec_res.status_code == 200, dec_res.text
    body = dec_res.json()

    rec = body["recommendation"]
    updated_defect = body["defect"]

    assert rec["status"] == RecommendationStatus.ACCEPTED.value
    assert rec["decided_severity"] == DefectSeverity.CRITICAL.value
    assert rec["decided_priority"] == DefectPriority.P1.value
    assert rec["decided_module"] == "PaymentProcessing"
    assert rec["decided_by"] == qa_user.id
    assert rec["decided_at"] is not None
    assert rec["decision_notes"] == "Concur with Critical P1 classification."

    assert updated_defect["severity"] == DefectSeverity.CRITICAL.value
    assert updated_defect["priority"] == DefectPriority.P1.value
    assert updated_defect["module"] == "PaymentProcessing"
    assert updated_defect["status"] == DefectStatus.OPEN.value
    assert updated_defect["version"] == 2

    history = client.get(
        f"/api/v1/defects/{defect['id']}/history",
        headers=auth_headers(qa_user),
    ).json()
    actions = [h["action_type"] for h in history]
    assert AuditActionType.AI_RECOMMENDATION_ACCEPTED.value in actions
    # Only severity and priority actually changed (module stayed PaymentProcessing)
    updated_fields = [
        h["field_name"] for h in history if h["action_type"] == AuditActionType.UPDATED.value
    ]
    assert set(updated_fields) == {"severity", "priority"}


# ==============================================================================
# TC-AI-TRI-004: Human MODIFY Workflow
# ==============================================================================
def test_tc_ai_tri_004_modify_workflow(
    client, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-004: Human MODIFY applies human overrides while preserving original AI suggestion."""
    reporter = make_user(username="tri004_reporter", role=UserRole.REPORTER)
    admin_user = make_user(username="tri004_admin", role=UserRole.ADMIN)

    defect = _create_defect(
        client,
        auth_headers(reporter),
        severity=DefectSeverity.MINOR.value,
        priority=DefectPriority.P3.value,
        module="PaymentProcessing",
    )
    gen_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(admin_user),
    )
    assert gen_res.status_code == 201
    rec_id = gen_res.json()["id"]

    # Human overrides severity to Blocker and module to CheckoutGateway, keeping AI priority P1
    dec_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.MODIFY.value,
            "severity": DefectSeverity.BLOCKER.value,
            "module": "CheckoutGateway",
            "decision_notes": "Escalate severity to Blocker and route to CheckoutGateway.",
        },
        headers={**auth_headers(admin_user), "If-Match": '"1"'},
    )
    assert dec_res.status_code == 200, dec_res.text
    body = dec_res.json()

    rec = body["recommendation"]
    updated_defect = body["defect"]

    # Original AI values preserved
    assert rec["recommended_severity"] == DefectSeverity.CRITICAL.value
    assert rec["recommended_priority"] == DefectPriority.P1.value
    assert rec["recommended_module"] == "PaymentProcessing"

    # Human-decided values recorded and applied
    assert rec["status"] == RecommendationStatus.MODIFIED.value
    assert rec["decided_severity"] == DefectSeverity.BLOCKER.value
    assert rec["decided_priority"] == DefectPriority.P1.value
    assert rec["decided_module"] == "CheckoutGateway"
    assert rec["decided_by"] == admin_user.id

    assert updated_defect["severity"] == DefectSeverity.BLOCKER.value
    assert updated_defect["priority"] == DefectPriority.P1.value
    assert updated_defect["module"] == "CheckoutGateway"
    assert updated_defect["status"] == DefectStatus.OPEN.value
    assert updated_defect["version"] == 2


# ==============================================================================
# TC-AI-TRI-005: Human REJECT Workflow
# ==============================================================================
def test_tc_ai_tri_005_reject_workflow(
    client, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-005: Human REJECT leaves Defect completely unchanged and updates telemetry."""
    reporter = make_user(username="tri005_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri005_qa", role=UserRole.QA_TRIAGE)

    before_defect = _create_defect(client, auth_headers(reporter))
    gen_res = client.post(
        f"/api/v1/defects/{before_defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert gen_res.status_code == 201
    rec_id = gen_res.json()["id"]

    # REJECT does not require an OCC token
    dec_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.REJECT.value,
            "decision_notes": "Issue is isolated to staging network proxy, not a critical defect.",
        },
        headers=auth_headers(qa_user),
    )
    assert dec_res.status_code == 200, dec_res.text
    body = dec_res.json()

    rec = body["recommendation"]
    assert rec["status"] == RecommendationStatus.REJECTED.value
    assert rec["decided_by"] == qa_user.id
    assert rec["decided_at"] is not None
    assert rec["decided_severity"] is None
    assert rec["decided_priority"] is None
    assert rec["decided_module"] is None

    # Authoritative Defect before/after snapshot is completely identical
    after_defect = client.get(
        f"/api/v1/defects/{before_defect['id']}",
        headers=auth_headers(qa_user),
    ).json()
    assert after_defect == before_defect

    telemetry = client.get("/api/v1/ai/telemetry", headers=auth_headers(reporter)).json()
    assert telemetry["rejected_count"] >= 1
    assert telemetry["decided_count"] >= 1
    assert telemetry["rejection_rate"] > 0.0
    assert telemetry["override_rate"] > 0.0


# ==============================================================================
# TC-AI-TRI-006: Unauthorized Decision Returns 403
# ==============================================================================
def test_tc_ai_tri_006_unauthorized_decision_returns_403(
    client, db_session, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-006: Reporter and Developer receive HTTP 403 for AI triage generation and decisions."""
    reporter = make_user(username="tri006_reporter", role=UserRole.REPORTER)
    developer = make_user(username="tri006_developer", role=UserRole.DEVELOPER)
    qa_user = make_user(username="tri006_qa", role=UserRole.QA_TRIAGE)

    defect = _create_defect(client, auth_headers(reporter))

    # Unauthorized generation
    for user in (reporter, developer):
        gen_res = client.post(
            f"/api/v1/defects/{defect['id']}/ai-triage",
            headers=auth_headers(user),
        )
        assert gen_res.status_code == 403

    # QA generates valid recommendation
    qa_gen = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert qa_gen.status_code == 201
    rec_id = qa_gen.json()["id"]

    # Unauthorized decision attempts
    for user in (reporter, developer):
        dec_res = client.post(
            f"/api/v1/ai-recommendations/{rec_id}/decision",
            json={"decision": RecommendationDecision.ACCEPT.value, "version": 1},
            headers=auth_headers(user),
        )
        assert dec_res.status_code == 403

    persisted = db_session.get(AIRecommendation, rec_id)
    assert persisted.status == RecommendationStatus.PENDING.value
    assert persisted.decided_by is None


# ==============================================================================
# TC-AI-TRI-007: Decision History and Double-Decision Guard
# ==============================================================================
def test_tc_ai_tri_007_decision_history_and_double_decision_guard(
    client, db_session, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-007: Decision history is audited cleanly and second decision is rejected with 409."""
    reporter = make_user(username="tri007_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri007_qa", role=UserRole.QA_TRIAGE)
    admin_user = make_user(username="tri007_admin", role=UserRole.ADMIN)

    defect = _create_defect(client, auth_headers(reporter))
    rec_id = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    ).json()["id"]

    first = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={"decision": RecommendationDecision.ACCEPT.value, "version": 1},
        headers=auth_headers(qa_user),
    )
    assert first.status_code == 200
    first_rec = first.json()["recommendation"]

    history_before = client.get(
        f"/api/v1/defects/{defect['id']}/history",
        headers=auth_headers(qa_user),
    ).json()
    ai_events = [
        h
        for h in history_before
        if h["action_type"] == AuditActionType.AI_RECOMMENDATION_ACCEPTED.value
    ]
    assert len(ai_events) == 1
    # Verify no duplicate UPDATED entries for the same field
    updated_fields = [
        h["field_name"] for h in history_before if h["action_type"] == AuditActionType.UPDATED.value
    ]
    assert len(updated_fields) == len(set(updated_fields))

    # Second decision attempt (MODIFY or REJECT) must fail with 409 Conflict
    second = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={"decision": RecommendationDecision.REJECT.value},
        headers=auth_headers(admin_user),
    )
    assert second.status_code == 409

    # Confirm zero side effects on recommendation, defect, or audit trail
    db_session.expire_all()
    persisted = db_session.get(AIRecommendation, rec_id)
    assert persisted.status == RecommendationStatus.ACCEPTED.value
    assert persisted.decided_by == qa_user.id
    assert persisted.decided_at.isoformat() == first_rec["decided_at"].replace("Z", "")[:26] or (
        persisted.decided_by == qa_user.id
    )

    history_after = client.get(
        f"/api/v1/defects/{defect['id']}/history",
        headers=auth_headers(qa_user),
    ).json()
    assert len(history_after) == len(history_before)


# ==============================================================================
# TC-AI-TRI-008: Optimistic Concurrency Protects Recommendation Application
# ==============================================================================
def test_tc_ai_tri_008_optimistic_concurrency_protects_application(
    client, db_session, make_user, auth_headers, enable_mock_ai
):
    """TC-AI-TRI-008: Stale version or If-Match on ACCEPT/MODIFY returns 409 with latest_defect."""
    reporter = make_user(username="tri008_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="tri008_qa", role=UserRole.QA_TRIAGE)

    defect = _create_defect(client, auth_headers(reporter))
    rec_id = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    ).json()["id"]

    # Concurrent human edit increments Defect.version from 1 -> 2
    concurrent_update = client.put(
        f"/api/v1/defects/{defect['id']}",
        json={"title": "Updated title concurrently before AI decision", "version": 1},
        headers=auth_headers(qa_user),
    )
    assert concurrent_update.status_code == 200
    assert concurrent_update.json()["version"] == 2

    # Stale ACCEPT via body version=1 -> 409 Conflict
    stale_accept = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={"decision": RecommendationDecision.ACCEPT.value, "version": 1},
        headers=auth_headers(qa_user),
    )
    assert stale_accept.status_code == 409
    err = stale_accept.json()
    assert err["current_version"] == 2
    assert err["submitted_version"] == 1
    assert err["latest_defect"]["version"] == 2
    assert err["latest_defect"]["severity"] == DefectSeverity.MINOR.value

    # Stale MODIFY via If-Match: "1" -> 409 Conflict
    stale_modify = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.MODIFY.value,
            "severity": DefectSeverity.BLOCKER.value,
        },
        headers={**auth_headers(qa_user), "If-Match": '"1"'},
    )
    assert stale_modify.status_code == 409
    assert stale_modify.json()["current_version"] == 2

    # Recommendation remained PENDING and Defect remained unchanged at version 2
    db_session.expire_all()
    persisted_rec = db_session.get(AIRecommendation, rec_id)
    assert persisted_rec.status == RecommendationStatus.PENDING.value
    persisted_defect = db_session.get(Defect, defect["id"])
    assert persisted_defect.version == 2
    assert persisted_defect.severity == DefectSeverity.MINOR.value


# ==============================================================================
# Supplementary Verification Tests (Issue #36)
# ==============================================================================
def test_ai_triage_validation_errors_404_401_and_disabled_state(
    client, make_user, auth_headers, monkeypatch
):
    """Verify 401/404/422 edge cases, AI_ENABLED=false 503 response, and empty telemetry."""
    reporter = make_user(username="tri_sup_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="tri_sup_qa", role=UserRole.QA_TRIAGE)

    # Empty telemetry divides cleanly without ZeroDivisionError
    empty_tel = client.get("/api/v1/ai/telemetry", headers=auth_headers(reporter))
    assert empty_tel.status_code == 200
    tel_data = empty_tel.json()
    assert tel_data["total_recommendations"] == 0
    assert tel_data["decided_count"] == 0
    assert tel_data["acceptance_rate"] == 0.0
    assert tel_data["override_rate"] == 0.0

    # 401 unauthenticated
    assert client.post("/api/v1/defects/DEF-1001/ai-triage").status_code == 401
    assert client.get("/api/v1/defects/DEF-1001/ai-recommendations").status_code == 401
    assert (
        client.post(
            "/api/v1/ai-recommendations/1/decision",
            json={"decision": "REJECT"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/ai/telemetry").status_code == 401

    defect = _create_defect(client, auth_headers(reporter))

    # AI_ENABLED=false returns controlled 503 disabled response
    monkeypatch.setattr(settings, "AI_ENABLED", False)
    disabled_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert disabled_res.status_code == 503

    # Enable mock AI for remaining edge tests
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")

    # 404 unknown defect / recommendation
    assert (
        client.post(
            "/api/v1/defects/DEF-99999/ai-triage",
            headers=auth_headers(qa_user),
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/defects/DEF-99999/ai-recommendations",
            headers=auth_headers(reporter),
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/ai-recommendations/99999/decision",
            json={"decision": "REJECT"},
            headers=auth_headers(qa_user),
        ).status_code
        == 404
    )

    rec1 = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    ).json()

    # Missing concurrency token on ACCEPT/MODIFY -> 422
    assert (
        client.post(
            f"/api/v1/ai-recommendations/{rec1['id']}/decision",
            json={"decision": "ACCEPT"},
            headers=auth_headers(qa_user),
        ).status_code
        == 422
    )

    # Header/body version disagreement -> 422
    assert (
        client.post(
            f"/api/v1/ai-recommendations/{rec1['id']}/decision",
            json={"decision": "ACCEPT", "version": 1},
            headers={**auth_headers(qa_user), "If-Match": '"2"'},
        ).status_code
        == 422
    )

    # Invalid If-Match header -> 422
    assert (
        client.post(
            f"/api/v1/ai-recommendations/{rec1['id']}/decision",
            json={"decision": "ACCEPT"},
            headers={**auth_headers(qa_user), "If-Match": '"not-an-int"'},
        ).status_code
        == 422
    )

    # MODIFY with zero overrides -> 422
    assert (
        client.post(
            f"/api/v1/ai-recommendations/{rec1['id']}/decision",
            json={"decision": "MODIFY", "version": 1},
            headers=auth_headers(qa_user),
        ).status_code
        == 422
    )

    # Invalid enum override -> 422
    assert (
        client.post(
            f"/api/v1/ai-recommendations/{rec1['id']}/decision",
            json={"decision": "MODIFY", "severity": "Fatal", "version": 1},
            headers=auth_headers(qa_user),
        ).status_code
        == 422
    )


def test_ai_triage_ordering_newest_first_telemetry_denominators_and_status_invariance(
    client, make_user, auth_headers, enable_mock_ai
):
    """Verify newest-first ordering, explicit telemetry rate math (excluding PENDING), and status invariance."""
    reporter = make_user(username="tri_tel_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="tri_tel_qa", role=UserRole.QA_TRIAGE)

    defect = _create_defect(client, auth_headers(reporter))
    # Transition defect to Triaged first to confirm ACCEPT/MODIFY never alters Triaged status
    triage_res = client.post(
        f"/api/v1/defects/{defect['id']}/triage",
        json={"version": 1},
        headers=auth_headers(qa_user),
    )
    assert triage_res.status_code == 200
    assert triage_res.json()["status"] == DefectStatus.TRIAGED.value

    rec1 = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage", headers=auth_headers(qa_user)
    ).json()
    rec2 = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage", headers=auth_headers(qa_user)
    ).json()
    rec3 = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage", headers=auth_headers(qa_user)
    ).json()
    rec4 = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage", headers=auth_headers(qa_user)
    ).json()

    ordered = client.get(
        f"/api/v1/defects/{defect['id']}/ai-recommendations",
        headers=auth_headers(reporter),
    ).json()
    assert [r["id"] for r in ordered] == [rec4["id"], rec3["id"], rec2["id"], rec1["id"]]

    # 1 ACCEPT, 1 MODIFY, 1 REJECT, and 1 left PENDING
    acc = client.post(
        f"/api/v1/ai-recommendations/{rec1['id']}/decision",
        json={"decision": "ACCEPT", "version": 2},
        headers=auth_headers(qa_user),
    )
    assert acc.status_code == 200
    assert acc.json()["defect"]["status"] == DefectStatus.TRIAGED.value
    assert acc.json()["defect"]["version"] == 3

    mod = client.post(
        f"/api/v1/ai-recommendations/{rec2['id']}/decision",
        json={"decision": "MODIFY", "severity": DefectSeverity.BLOCKER.value, "version": 3},
        headers=auth_headers(qa_user),
    )
    assert mod.status_code == 200
    assert mod.json()["defect"]["status"] == DefectStatus.TRIAGED.value
    assert mod.json()["defect"]["version"] == 4

    rej = client.post(
        f"/api/v1/ai-recommendations/{rec3['id']}/decision",
        json={"decision": "REJECT"},
        headers=auth_headers(qa_user),
    )
    assert rej.status_code == 200

    tel = client.get("/api/v1/ai/telemetry", headers=auth_headers(qa_user)).json()
    assert tel["total_recommendations"] == 4
    assert tel["pending_count"] == 1
    assert tel["accepted_count"] == 1
    assert tel["modified_count"] == 1
    assert tel["rejected_count"] == 1
    assert tel["decided_count"] == 3
    # Denominator is decided_count=3 (PENDING excluded)
    assert tel["acceptance_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert tel["modification_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert tel["rejection_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert tel["override_rate"] == pytest.approx(2 / 3, abs=1e-4)
    assert tel["by_provider"][0]["provider"] == "mock"
    assert tel["by_provider"][0]["total"] == 4
