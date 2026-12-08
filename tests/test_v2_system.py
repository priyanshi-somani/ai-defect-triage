"""Version 2 End-to-End System Tests (TC-V2-SYS-001 through TC-V2-SYS-008).

Official Planned System Test Cases (docs/test-plan.md & requirements-test-traceability.md):
- TC-V2-SYS-001: E2E duplicate detection & human confirmation
- TC-V2-SYS-002: E2E advisory AI triage -> QA ACCEPT
- TC-V2-SYS-003: E2E advisory AI triage -> QA MODIFY
- TC-V2-SYS-004: E2E advisory AI triage -> QA REJECT
- TC-V2-SYS-005: E2E malformed/invalid AI output recovery
- TC-V2-SYS-006: E2E AI timeout/outage fail-open to V1 manual workflow
- TC-V2-SYS-007: E2E privacy sanitization before AI provider call
- TC-V2-SYS-008: Final V1 + V2 release/regression invariant verification
"""

import ast
from pathlib import Path
import re
from typing import Any, Callable, Dict, List

from alembic.config import Config
from alembic.script import ScriptDirectory
import httpx
import pytest
from sqlalchemy import select

from backend.ai import AIProvider, AIProviderTimeoutError
from backend.config import Settings, settings
from backend.database import Base
from backend.models import (
    AIRecommendation,
    AuditActionType,
    Defect,
    DefectHistory,
    DefectPriority,
    DefectSeverity,
    DefectStatus,
    DuplicateCandidate,
    DuplicateStatus,
    RecommendationDecision,
    RecommendationStatus,
    UserRole,
)
from backend.schemas.ai import AIProviderTriageOutput, AITriageInput
from backend.services.ai_evaluation import AIEvaluationService


DEFAULT_TEST_PASSWORD = "SystemTestPassword123!"


def _login_headers(client, username: str, password: str = DEFAULT_TEST_PASSWORD) -> Dict[str, str]:
    """Authenticate via POST /api/v1/auth/login and return Bearer Authorization headers."""
    res = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_defect(client, headers: Dict[str, str], **overrides: Any) -> Dict[str, Any]:
    """Create a valid defect through the REST API and return its JSON payload."""
    payload: Dict[str, Any] = {
        "title": "Payment gateway timeout on international checkout",
        "description": (
            "Submitting an international card checkout request hangs for 60 seconds "
            "and fails with HTTP 504 gateway timeout."
        ),
        "steps_to_reproduce": "1. Add item to cart.\n2. Open checkout.\n3. Submit payment.",
        "expected_result": "Payment completes cleanly within 3 seconds.",
        "actual_result": "Server hangs and returns HTTP 504 ERR_PAYMENT_TIMEOUT.",
        "environment": "Windows 11 / Chrome 124 / Staging",
        "module": "PaymentProcessing",
        "severity": DefectSeverity.MINOR.value,
        "priority": DefectPriority.P3.value,
    }
    payload.update(overrides)
    res = client.post("/api/v1/defects", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


class _FaultProvider(AIProvider):
    """Fault-injected AIProvider returning arbitrary outputs or raising configured exceptions."""

    def __init__(self, handler: Callable[[AITriageInput], Any]) -> None:
        self._handler = handler

    @property
    def provider_name(self) -> str:
        return "fault-provider"

    @property
    def model_name(self) -> str:
        return "fault-model-v1"

    def analyze_triage(self, payload: AITriageInput) -> Any:
        return self._handler(payload)


class _SpyProvider(AIProvider):
    """Spy AIProvider capturing sanitized payloads received across the provider boundary."""

    def __init__(self) -> None:
        self.captured_payloads: List[AITriageInput] = []

    @property
    def provider_name(self) -> str:
        return "spy-provider"

    @property
    def model_name(self) -> str:
        return "spy-model-v1"

    def analyze_triage(self, payload: AITriageInput) -> AIProviderTriageOutput:
        self.captured_payloads.append(payload)
        return AIProviderTriageOutput(
            severity=DefectSeverity.CRITICAL,
            priority=DefectPriority.P1,
            module=payload.module,
            summary="Advisory summary generated strictly from sanitized defect payload.",
            tags=["privacy", "advisory"],
            confidence=0.91,
            rationale="Sanitized input verified by spy provider.",
        )


@pytest.fixture
def enable_mock_ai(monkeypatch):
    """Explicitly enable deterministic offline MockAIProvider for V2 system scenarios."""
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")


# ==============================================================================
# TC-V2-SYS-001: Duplicate Detection & Human Confirmation E2E
# ==============================================================================
def test_tc_v2_sys_001_duplicate_analysis_and_human_confirmation(
    client, db_session, make_user
):
    """TC-V2-SYS-001: Duplicate analysis ranks candidates with zero auto-suppression; QA confirms/dismisses."""
    reporter = make_user(
        username="v2sys001_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    developer = make_user(
        username="v2sys001_dev", password=DEFAULT_TEST_PASSWORD, role=UserRole.DEVELOPER
    )
    qa_user = make_user(
        username="v2sys001_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    dev_headers = _login_headers(client, developer.username)
    qa_headers = _login_headers(client, qa_user.username)

    existing_match = _create_defect(
        client,
        rep_headers,
        severity=DefectSeverity.CRITICAL.value,
        priority=DefectPriority.P1.value,
    )
    unrelated = _create_defect(
        client,
        rep_headers,
        title="Settings footer displays outdated copyright year",
        description=(
            "The static footer copyright banner renders an outdated year string "
            "on the user profile preferences screen."
        ),
        steps_to_reproduce="1. Open settings.\n2. Scroll to page footer.",
        expected_result="Current copyright year is rendered.",
        actual_result="Previous year text is displayed in the footer.",
        module="StaticUI",
        severity=DefectSeverity.TRIVIAL.value,
        priority=DefectPriority.P4.value,
    )
    new_defect = _create_defect(
        client,
        rep_headers,
        title="International checkout times out at payment gateway",
        description=(
            "International credit card payment submission hangs in checkout and "
            "fails with HTTP 504 gateway timeout."
        ),
        actual_result="Payment gateway returns HTTP 504 ERR_PAYMENT_TIMEOUT after 60s.",
        severity=DefectSeverity.CRITICAL.value,
        priority=DefectPriority.P1.value,
    )

    # Trigger duplicate analysis
    analyze_res = client.post(
        f"/api/v1/defects/{new_defect['id']}/duplicates/analyze",
        headers=rep_headers,
    )
    assert analyze_res.status_code == 200, analyze_res.text
    analysis = analyze_res.json()
    assert analysis["source_defect_id"] == new_defect["id"]
    assert analysis["total_evaluated"] == 2
    assert len(analysis["candidates"]) == 2

    top_cand = analysis["candidates"][0]
    assert top_cand["rank"] == 1
    assert top_cand["candidate_defect_id"] == existing_match["id"]
    assert top_cand["similarity_score"] >= analysis["threshold"]
    assert top_cand["meets_threshold"] is True
    assert top_cand["confirmed_status"] == DuplicateStatus.CANDIDATE.value
    assert top_cand["explanation"]["matching_module"] is True
    assert "HTTP_504" in top_cand["explanation"]["shared_error_codes"]

    unrelated_cand = next(
        c for c in analysis["candidates"] if c["candidate_defect_id"] == unrelated["id"]
    )
    assert unrelated_cand["meets_threshold"] is False
    assert unrelated_cand["confirmed_status"] == DuplicateStatus.CANDIDATE.value

    # Verify GET retrieval preserves ranked order and no Defect was mutated/suppressed
    list_res = client.get(
        f"/api/v1/defects/{new_defect['id']}/duplicates",
        headers=qa_headers,
    )
    assert list_res.status_code == 200
    assert [c["id"] for c in list_res.json()] == [c["id"] for c in analysis["candidates"]]

    for defect_snapshot in (existing_match, new_defect):
        fetched = client.get(
            f"/api/v1/defects/{defect_snapshot['id']}",
            headers=qa_headers,
        ).json()
        assert fetched == defect_snapshot
        assert fetched["status"] == DefectStatus.OPEN.value
        assert fetched["version"] == 1

    # RBAC boundary: Reporter & Developer cannot confirm/dismiss duplicates
    for unauthorized_headers in (rep_headers, dev_headers):
        denied = client.post(
            f"/api/v1/duplicates/{top_cand['id']}/decision",
            json={"decision": DuplicateStatus.CONFIRMED_DUPLICATE.value},
            headers=unauthorized_headers,
        )
        assert denied.status_code == 403

    # QA explicitly confirms the known duplicate and dismisses the unrelated candidate
    confirm_res = client.post(
        f"/api/v1/duplicates/{top_cand['id']}/decision",
        json={
            "decision": DuplicateStatus.CONFIRMED_DUPLICATE.value,
            "confirmation_notes": "Confirmed same international 3DS payment gateway timeout.",
        },
        headers=qa_headers,
    )
    assert confirm_res.status_code == 200, confirm_res.text
    confirmed = confirm_res.json()
    assert confirmed["confirmed_status"] == DuplicateStatus.CONFIRMED_DUPLICATE.value
    assert confirmed["confirmed_by"] == qa_user.id
    assert confirmed["confirmed_at"] is not None

    dismiss_res = client.post(
        f"/api/v1/duplicates/{unrelated_cand['id']}/decision",
        json={
            "decision": DuplicateStatus.DISMISSED.value,
            "confirmation_notes": "Unrelated StaticUI cosmetic issue.",
        },
        headers=qa_headers,
    )
    assert dismiss_res.status_code == 200, dismiss_res.text
    assert dismiss_res.json()["confirmed_status"] == DuplicateStatus.DISMISSED.value

    # Verify DB persistence, DefectHistory audit trail, and invariant Defect status/version
    db_cand = db_session.get(DuplicateCandidate, top_cand["id"])
    assert db_cand.confirmed_status == DuplicateStatus.CONFIRMED_DUPLICATE.value
    assert db_cand.confirmed_by == qa_user.id

    history = client.get(
        f"/api/v1/defects/{new_defect['id']}/history",
        headers=qa_headers,
    ).json()
    action_types = [entry["action_type"] for entry in history]
    assert AuditActionType.DUPLICATE_CONFIRMED.value in action_types
    assert AuditActionType.DUPLICATE_DISMISSED.value in action_types

    final_source = client.get(
        f"/api/v1/defects/{new_defect['id']}",
        headers=qa_headers,
    ).json()
    assert final_source["status"] == DefectStatus.OPEN.value
    assert final_source["version"] == 1


# ==============================================================================
# TC-V2-SYS-002: Advisory AI Triage -> Human ACCEPT E2E
# ==============================================================================
def test_tc_v2_sys_002_ai_triage_and_human_accept(
    client, db_session, make_user, enable_mock_ai
):
    """TC-V2-SYS-002: AI triage stays advisory PENDING until QA ACCEPTs with valid OCC token."""
    reporter = make_user(
        username="v2sys002_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_user = make_user(
        username="v2sys002_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_user.username)

    before_defect = _create_defect(
        client,
        rep_headers,
        severity=DefectSeverity.MINOR.value,
        priority=DefectPriority.P3.value,
    )

    # Generate advisory recommendation
    gen_res = client.post(
        f"/api/v1/defects/{before_defect['id']}/ai-triage",
        headers=qa_headers,
    )
    assert gen_res.status_code == 201, gen_res.text
    rec = gen_res.json()
    assert rec["status"] == RecommendationStatus.PENDING.value
    assert rec["recommended_severity"] == DefectSeverity.CRITICAL.value
    assert rec["recommended_priority"] == DefectPriority.P1.value
    assert rec["recommended_module"] == "PaymentProcessing"
    assert rec["provider"] == "mock"
    assert rec["model"] == "deterministic-mock-v1"

    # Defect remains unchanged while recommendation is PENDING
    pre_decision_defect = client.get(
        f"/api/v1/defects/{before_defect['id']}",
        headers=qa_headers,
    ).json()
    assert pre_decision_defect == before_defect

    # Stale OCC token rejected with 409 Conflict
    stale_res = client.post(
        f"/api/v1/ai-recommendations/{rec['id']}/decision",
        json={"decision": RecommendationDecision.ACCEPT.value, "version": 99},
        headers=qa_headers,
    )
    assert stale_res.status_code == 409

    # Valid ACCEPT applies recommended fields with OCC increment and no lifecycle transition
    accept_res = client.post(
        f"/api/v1/ai-recommendations/{rec['id']}/decision",
        json={
            "decision": RecommendationDecision.ACCEPT.value,
            "decision_notes": "Verified HTTP 504 checkout impact warrants Critical/P1.",
            "version": 1,
        },
        headers=qa_headers,
    )
    assert accept_res.status_code == 200, accept_res.text
    body = accept_res.json()
    assert body["recommendation"]["status"] == RecommendationStatus.ACCEPTED.value
    assert body["recommendation"]["decided_by"] == qa_user.id
    assert body["defect"]["severity"] == DefectSeverity.CRITICAL.value
    assert body["defect"]["priority"] == DefectPriority.P1.value
    assert body["defect"]["module"] == "PaymentProcessing"
    assert body["defect"]["version"] == 2
    assert body["defect"]["status"] == DefectStatus.OPEN.value

    db_rec = db_session.get(AIRecommendation, rec["id"])
    assert db_rec.status == RecommendationStatus.ACCEPTED.value

    history = client.get(
        f"/api/v1/defects/{before_defect['id']}/history",
        headers=qa_headers,
    ).json()
    actions = [h["action_type"] for h in history]
    assert AuditActionType.AI_RECOMMENDATION_ACCEPTED.value in actions
    updated_fields = {
        h["field_name"] for h in history if h["action_type"] == AuditActionType.UPDATED.value
    }
    assert updated_fields == {"severity", "priority"}


# ==============================================================================
# TC-V2-SYS-003: Advisory AI Triage -> Human MODIFY E2E
# ==============================================================================
def test_tc_v2_sys_003_ai_triage_and_human_modify(
    client, db_session, make_user, enable_mock_ai
):
    """TC-V2-SYS-003: QA MODIFY applies authoritative human overrides, preserves AI values, and audits deltas."""
    reporter = make_user(
        username="v2sys003_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_user = make_user(
        username="v2sys003_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_user.username)

    defect = _create_defect(
        client,
        rep_headers,
        severity=DefectSeverity.MINOR.value,
        priority=DefectPriority.P1.value,
        module="PaymentProcessing",
    )

    gen_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=qa_headers,
    )
    assert gen_res.status_code == 201
    rec_id = gen_res.json()["id"]

    # Missing OCC token rejected (422); stale If-Match rejected (409)
    missing_occ = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.MODIFY.value,
            "severity": DefectSeverity.BLOCKER.value,
        },
        headers=qa_headers,
    )
    assert missing_occ.status_code == 422

    stale_occ = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.MODIFY.value,
            "severity": DefectSeverity.BLOCKER.value,
        },
        headers={**qa_headers, "If-Match": '"99"'},
    )
    assert stale_occ.status_code == 409
    assert stale_occ.json()["current_version"] == 1

    # QA submits authoritative human overrides using If-Match
    modify_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.MODIFY.value,
            "severity": DefectSeverity.BLOCKER.value,
            "module": "CheckoutGateway",
            "decision_notes": "All international cards blocked; escalate to Blocker in CheckoutGateway.",
        },
        headers={**qa_headers, "If-Match": '"1"'},
    )
    assert modify_res.status_code == 200, modify_res.text
    body = modify_res.json()
    rec = body["recommendation"]
    updated_defect = body["defect"]

    # Original AI values preserved; decided values capture final reviewed tuple
    assert rec["status"] == RecommendationStatus.MODIFIED.value
    assert rec["recommended_severity"] == DefectSeverity.CRITICAL.value
    assert rec["recommended_priority"] == DefectPriority.P1.value
    assert rec["recommended_module"] == "PaymentProcessing"
    assert rec["decided_severity"] == DefectSeverity.BLOCKER.value
    assert rec["decided_priority"] == DefectPriority.P1.value
    assert rec["decided_module"] == "CheckoutGateway"

    assert updated_defect["severity"] == DefectSeverity.BLOCKER.value
    assert updated_defect["priority"] == DefectPriority.P1.value
    assert updated_defect["module"] == "CheckoutGateway"
    assert updated_defect["version"] == 2
    assert updated_defect["status"] == DefectStatus.OPEN.value

    history = client.get(
        f"/api/v1/defects/{defect['id']}/history",
        headers=qa_headers,
    ).json()
    mod_events = [
        h for h in history if h["action_type"] == AuditActionType.AI_RECOMMENDATION_MODIFIED.value
    ]
    assert len(mod_events) == 1
    assert "MODIFIED(Blocker, P1-Immediate, CheckoutGateway)" in mod_events[0]["new_value"]
    updated_deltas = {
        h["field_name"]: (h["old_value"], h["new_value"])
        for h in history
        if h["action_type"] == AuditActionType.UPDATED.value
    }
    assert updated_deltas == {
        "severity": ("Minor", "Blocker"),
        "module": ("PaymentProcessing", "CheckoutGateway"),
    }
    assert "priority" not in updated_deltas


# ==============================================================================
# TC-V2-SYS-004: Advisory AI Triage -> Human REJECT E2E
# ==============================================================================
def test_tc_v2_sys_004_ai_triage_and_human_reject(
    client, db_session, make_user, enable_mock_ai
):
    """TC-V2-SYS-004: QA REJECT leaves Defect & version unchanged, audits rejection, updates telemetry."""
    reporter = make_user(
        username="v2sys004_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_user = make_user(
        username="v2sys004_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_user.username)

    before_defect = _create_defect(client, rep_headers)
    before_telemetry = client.get("/api/v1/ai/telemetry", headers=qa_headers).json()

    gen_res = client.post(
        f"/api/v1/defects/{before_defect['id']}/ai-triage",
        headers=qa_headers,
    )
    assert gen_res.status_code == 201
    rec_id = gen_res.json()["id"]

    # REJECT requires no Defect OCC token and leaves Defect untouched
    reject_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={
            "decision": RecommendationDecision.REJECT.value,
            "decision_notes": "Transient staging sandbox hiccup, not a product Critical/P1.",
        },
        headers=qa_headers,
    )
    assert reject_res.status_code == 200, reject_res.text
    body = reject_res.json()
    assert body["recommendation"]["status"] == RecommendationStatus.REJECTED.value
    assert body["recommendation"]["decided_severity"] is None
    assert body["recommendation"]["decided_priority"] is None
    assert body["recommendation"]["decided_module"] is None
    assert body["defect"] == before_defect
    assert body["defect"]["version"] == 1

    # Double decision prevented
    double_res = client.post(
        f"/api/v1/ai-recommendations/{rec_id}/decision",
        json={"decision": RecommendationDecision.ACCEPT.value, "version": 1},
        headers=qa_headers,
    )
    assert double_res.status_code == 409

    # Audit & telemetry verification
    history = client.get(
        f"/api/v1/defects/{before_defect['id']}/history",
        headers=qa_headers,
    ).json()
    assert any(
        h["action_type"] == AuditActionType.AI_RECOMMENDATION_REJECTED.value
        for h in history
    )

    after_telemetry = client.get("/api/v1/ai/telemetry", headers=qa_headers).json()
    assert after_telemetry["rejected_count"] == before_telemetry["rejected_count"] + 1
    assert after_telemetry["decided_count"] == before_telemetry["decided_count"] + 1
    assert after_telemetry["rejection_rate"] > 0.0
    assert after_telemetry["override_rate"] > 0.0


# ==============================================================================
# TC-V2-SYS-005: Malformed / Invalid AI Output Recovery E2E
# ==============================================================================
def test_tc_v2_sys_005_malformed_ai_output_recovery(
    client, db_session, make_user, monkeypatch
):
    """TC-V2-SYS-005: Malformed/schema-invalid AI outputs fail cleanly without DB persistence; app stays usable."""
    reporter = make_user(
        username="v2sys005_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_user = make_user(
        username="v2sys005_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_user.username)

    before_defect = _create_defect(client, rep_headers)

    bad_outputs: List[Any] = [
        "{not-valid-json",
        {
            "severity": "Fatal",  # Invalid DefectSeverity enum
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Valid length summary with invalid severity enum.",
            "tags": ["payment"],
            "confidence": 0.9,
        },
        {
            "severity": "Critical",
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Valid length summary with invalid confidence.",
            "tags": ["payment"],
            "confidence": 1.75,  # Out of [0.0, 1.0]
        },
    ]

    for bad_payload in bad_outputs:
        monkeypatch.setattr(
            "backend.services.ai_triage_service.get_ai_provider",
            lambda _out=bad_payload: _FaultProvider(lambda _p: _out),
        )
        res = client.post(
            f"/api/v1/defects/{before_defect['id']}/ai-triage",
            headers=qa_headers,
        )
        assert res.status_code == 502

    # Zero AIRecommendation rows persisted; Defect unchanged
    recs_res = client.get(
        f"/api/v1/defects/{before_defect['id']}/ai-recommendations",
        headers=qa_headers,
    )
    assert recs_res.status_code == 200
    assert recs_res.json() == []
    assert (
        db_session.execute(
            select(AIRecommendation).where(AIRecommendation.defect_id == before_defect["id"])
        )
        .scalars()
        .all()
        == []
    )
    assert (
        client.get(f"/api/v1/defects/{before_defect['id']}", headers=qa_headers).json()
        == before_defect
    )

    # Normal V1 request continues working cleanly after malformed AI failures
    update_res = client.put(
        f"/api/v1/defects/{before_defect['id']}",
        json={
            "severity": DefectSeverity.CRITICAL.value,
            "version": 1,
        },
        headers=qa_headers,
    )
    assert update_res.status_code == 200
    assert update_res.json()["version"] == 2

    triage_res = client.post(
        f"/api/v1/defects/{before_defect['id']}/triage",
        json={"version": 2},
        headers=qa_headers,
    )
    assert triage_res.status_code == 200
    assert triage_res.json()["status"] == DefectStatus.TRIAGED.value
    assert triage_res.json()["version"] == 3


# ==============================================================================
# TC-V2-SYS-006: AI Provider Outage / Timeout + Full V1 Recovery E2E
# ==============================================================================
def test_tc_v2_sys_006_ai_outage_v1_manual_workflow_resiliency(
    client, db_session, make_user, monkeypatch
):
    """TC-V2-SYS-006: Provider timeout/outage fails cleanly while full V1 lifecycle completes end-to-end."""
    reporter = make_user(
        username="v2sys006_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_lead = make_user(
        username="v2sys006_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )
    developer = make_user(
        username="v2sys006_dev", password=DEFAULT_TEST_PASSWORD, role=UserRole.DEVELOPER
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_lead.username)
    dev_headers = _login_headers(client, developer.username)

    defect = _create_defect(client, rep_headers)
    defect_id = defect["id"]

    # 1. Timeout fails cleanly with 504
    def _timeout(_p):
        raise AIProviderTimeoutError("Simulated AI gateway timeout")

    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        lambda: _FaultProvider(_timeout),
    )
    timeout_res = client.post(
        f"/api/v1/defects/{defect_id}/ai-triage",
        headers=qa_headers,
    )
    assert timeout_res.status_code == 504

    # 2. Upstream connection outage fails cleanly with 502
    def _connect_err(_p):
        raise httpx.ConnectError("Simulated AI provider outage")

    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        lambda: _FaultProvider(_connect_err),
    )
    outage_res = client.post(
        f"/api/v1/defects/{defect_id}/ai-triage",
        headers=qa_headers,
    )
    assert outage_res.status_code == 502

    # Zero recommendations stored and defect remains Open at version 1
    assert (
        client.get(
            f"/api/v1/defects/{defect_id}/ai-recommendations",
            headers=qa_headers,
        ).json()
        == []
    )
    assert (
        client.get(f"/api/v1/defects/{defect_id}", headers=qa_headers).json() == defect
    )

    # 3. Full V1 manual lifecycle completes despite ongoing AI outage
    evid_res = client.get(
        f"/api/v1/defects/{defect_id}/validate-evidence",
        headers=qa_headers,
    )
    assert evid_res.status_code == 200
    assert evid_res.json()["is_valid"] is True

    triage_res = client.post(
        f"/api/v1/defects/{defect_id}/triage",
        json={"version": 1},
        headers=qa_headers,
    )
    assert triage_res.status_code == 200
    assert triage_res.json()["status"] == DefectStatus.TRIAGED.value
    assert triage_res.json()["version"] == 2

    assign_res = client.post(
        f"/api/v1/defects/{defect_id}/assign",
        json={"assignee_id": developer.id, "version": 2},
        headers=qa_headers,
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["status"] == DefectStatus.ASSIGNED.value
    assert assign_res.json()["version"] == 3

    start_res = client.post(
        f"/api/v1/defects/{defect_id}/start-progress",
        headers=dev_headers,
    )
    assert start_res.status_code == 200
    assert start_res.json()["status"] == DefectStatus.IN_PROGRESS.value
    assert start_res.json()["version"] == 4

    resolve_res = client.post(
        f"/api/v1/defects/{defect_id}/resolve",
        json={
            "root_cause": "Gateway HTTP client connection pool exhausted under 3DS load.",
            "resolution_notes": "Configured bounded connection pool and async retry timeout.",
            "fix_reference": "commit:v2sys006-fix",
            "version": 4,
        },
        headers=dev_headers,
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["status"] == DefectStatus.FIXED.value
    assert resolve_res.json()["version"] == 5

    retest_res = client.post(
        f"/api/v1/defects/{defect_id}/retest",
        headers=qa_headers,
    )
    assert retest_res.status_code == 200
    assert retest_res.json()["status"] == DefectStatus.RETEST.value
    assert retest_res.json()["version"] == 6

    close_res = client.post(
        f"/api/v1/defects/{defect_id}/close",
        json={
            "verification_notes": "Verified full V1 manual recovery and closure on Staging.",
            "version": 6,
        },
        headers=qa_headers,
    )
    assert close_res.status_code == 200
    closed = close_res.json()
    assert closed["status"] == DefectStatus.CLOSED.value
    assert closed["version"] == 7

    history = client.get(
        f"/api/v1/defects/{defect_id}/history",
        headers=rep_headers,
    ).json()
    assert len(history) >= 7
    assert history[0]["action_type"] == AuditActionType.CREATED.value
    assert history[-1]["new_value"] == DefectStatus.CLOSED.value


# ==============================================================================
# TC-V2-SYS-007: Privacy Sanitization End-to-End with Spy Provider
# ==============================================================================
def test_tc_v2_sys_007_end_to_end_privacy_sanitization(
    client, db_session, make_user, monkeypatch
):
    """TC-V2-SYS-007: Secrets/PII redacted before AIProvider; metadata stores counts only; DB preserved."""
    reporter = make_user(
        username="v2sys007_rep", password=DEFAULT_TEST_PASSWORD, role=UserRole.REPORTER
    )
    qa_user = make_user(
        username="v2sys007_qa", password=DEFAULT_TEST_PASSWORD, role=UserRole.QA_TRIAGE
    )

    rep_headers = _login_headers(client, reporter.username)
    qa_headers = _login_headers(client, qa_user.username)

    raw_api_key = "sk-synthSystemKey9876543210"
    raw_token = "eyJhbGciOiJIUzI1NiJ9.synthSysPayload.synthSysSig"
    raw_password = "SynthSystemPassword99!"
    raw_url = "http://10.0.1.5:8080/internal/checkout"
    raw_ip = "192.168.10.25"
    raw_email = "qa.ops.synth@example.com"

    defect = _create_defect(
        client,
        rep_headers,
        title=f"Checkout fails calling {raw_url} for {raw_email}",
        description=(
            f"Calling {raw_url} from {raw_ip} with api_key={raw_api_key}, "
            f"Bearer {raw_token}, and password={raw_password} failed for {raw_email}."
        ),
        steps_to_reproduce=f"1. Send Bearer {raw_token}.\n2. Call {raw_url} on {raw_ip}.",
        actual_result=f"Rejected password={raw_password} for {raw_email}.",
    )

    spy = _SpyProvider()
    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        lambda: spy,
    )

    res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=qa_headers,
    )
    assert res.status_code == 201, res.text
    rec = res.json()

    # 1. Spy received exactly one sanitized payload containing zero raw secrets
    assert len(spy.captured_payloads) == 1
    captured = spy.captured_payloads[0]
    combined_captured = " ".join(
        [
            captured.title,
            captured.description,
            captured.steps_to_reproduce,
            captured.expected_result,
            captured.actual_result,
            captured.environment,
            captured.module,
        ]
    )
    for raw_secret in (raw_api_key, raw_token, raw_password, raw_url, raw_ip, raw_email):
        assert raw_secret not in combined_captured

    assert "[REDACTED_API_KEY]" in captured.description
    assert "[REDACTED_TOKEN]" in captured.description
    assert "[REDACTED_PASSWORD]" in captured.description
    assert "[REDACTED_INTERNAL_URL]" in captured.title
    assert "[REDACTED_PRIVATE_IP]" in captured.description
    assert "[REDACTED_EMAIL]" in captured.title

    # 2. Metadata stores only counts/categories — never raw secrets
    meta = rec["sanitized_payload_meta"]
    assert meta["sanitized"] is True
    assert meta["total_redactions"] >= 7
    for expected_cat in (
        "api_key",
        "token",
        "password",
        "internal_url",
        "private_ip",
        "email",
    ):
        assert meta["redacted_counts"][expected_cat] >= 1

    meta_serialized = str(meta) + str(rec["recommended_summary"]) + str(rec["raw_response_meta"])
    for raw_secret in (raw_api_key, raw_token, raw_password, raw_url, raw_ip, raw_email):
        assert raw_secret not in meta_serialized

    # 3. Original Defect in DB remains unmodified
    db_defect = db_session.get(Defect, defect["id"])
    assert raw_url in db_defect.title
    assert raw_api_key in db_defect.description
    assert raw_ip in db_defect.description
    assert db_defect.version == 1


# ==============================================================================
# TC-V2-SYS-008: Final Release & Regression Invariant Verification
# ==============================================================================
def test_tc_v2_sys_008_full_v1_v2_regression_verification(client, monkeypatch):
    """TC-V2-SYS-008: Verify v2.0.0 release invariants, migrations, docs, isolation, and eval baseline."""
    repo_root = Path(__file__).resolve().parent.parent

    # 1. Release configuration & health endpoint invariants
    for env_var in (
        "AI_ENABLED",
        "AI_PROVIDER",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "AI_TIMEOUT_SECONDS",
        "AI_DUPLICATE_TOP_N",
        "AI_DUPLICATE_THRESHOLD",
    ):
        monkeypatch.delenv(env_var, raising=False)

    clean_defaults = Settings(_env_file=None)
    assert clean_defaults.VERSION == "2.0.0"
    assert clean_defaults.AI_ENABLED is False
    assert clean_defaults.AI_PROVIDER == "mock"
    assert clean_defaults.GEMINI_API_KEY is None
    assert clean_defaults.AI_DUPLICATE_THRESHOLD == 0.35
    assert clean_defaults.AI_DUPLICATE_TOP_N == 5
    assert settings.VERSION == "2.0.0"

    health_res = client.get("/api/v1/health")
    assert health_res.status_code == 200
    assert health_res.json() == {
        "status": "healthy",
        "version": "2.0.0",
        "environment": settings.ENVIRONMENT,
    }

    # 2. ORM tables & Alembic migration script chain verification
    assert {
        "users",
        "defects",
        "defect_history",
        "ai_recommendations",
        "duplicate_candidates",
    }.issubset(Base.metadata.tables.keys())

    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "alembic"))
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    assert script_dir.get_current_head() == "219d2e8b41d9"
    head_rev = script_dir.get_revision("219d2e8b41d9")
    assert head_rev is not None
    assert head_rev.down_revision == "73aee0214046"

    # 3. Required V2 release documentation & evaluation dataset artifacts exist
    required_artifacts = [
        repo_root / "docs" / "testing" / "v2-system-test-results.md",
        repo_root / "docs" / "testing" / "v2-evaluation-results.md",
        repo_root / "docs" / "testing" / "requirements-test-traceability.md",
        repo_root / "docs" / "testing" / "test-environment.md",
        repo_root / "docs" / "testing" / "requirements-v2-lock.txt",
        repo_root / "docs" / "risk-register.md",
        repo_root / "docs" / "v2-issue-backlog.md",
        repo_root / "tests" / "datasets" / "v2_eval_dataset.json",
    ]
    for artifact in required_artifacts:
        assert artifact.exists(), f"Missing release artifact: {artifact}"
        assert artifact.stat().st_size > 0, f"Empty release artifact: {artifact}"

    # 4. Architectural isolation: zero AI SDKs in requirements.txt & zero AI imports in V1 core
    req_text = (repo_root / "requirements.txt").read_text(encoding="utf-8").lower()
    for banned in ("openai", "anthropic", "google-generativeai", "google-genai", "langchain"):
        assert not re.search(rf"(^|\n)\s*{re.escape(banned)}(\s*[=><~!].*)?($|\n)", req_text)

    v1_modules = [
        repo_root / "backend" / "services" / "auth_service.py",
        repo_root / "backend" / "services" / "defect_service.py",
        repo_root / "backend" / "services" / "evidence_validation_service.py",
        repo_root / "backend" / "services" / "workflow_service.py",
        repo_root / "backend" / "api" / "auth.py",
        repo_root / "backend" / "api" / "defects.py",
        repo_root / "backend" / "api" / "health.py",
    ]
    forbidden_prefixes = (
        "backend.ai",
        "backend.services.ai_triage_service",
        "backend.services.sanitization_service",
        "backend.api.ai_triage",
    )
    for mod_path in v1_modules:
        tree = ast.parse(mod_path.read_text(encoding="utf-8"), filename=str(mod_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes)

    # 5. Deterministic offline evaluation harness runs cleanly
    report = AIEvaluationService.run_evaluation()
    assert report.duplicate_evaluation.total_pairs == 24
    assert report.triage_evaluation.total_cases == 16
    assert report.oversight_evaluation.total_examples == 10
