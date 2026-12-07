"""Tests for Version 2 deterministic duplicate detection and human confirmation.

Official Planned Test Cases (docs/test-plan.md & requirements-test-traceability.md):
- TC-AI-DUP-001: Known duplicate ranks highly
- TC-AI-DUP-002: Unrelated defect ranks low
- TC-AI-DUP-003: Keyword-overlap near-miss does not auto-mark duplicate
- TC-AI-DUP-004: No automatic suppression or closure
- TC-AI-DUP-005: Unauthorized user cannot confirm duplicate
- TC-AI-DUP-006: QA/Admin confirmation is audited
"""

import pytest
from sqlalchemy import select

from backend.models import (
    AuditActionType,
    Defect,
    DefectHistory,
    DefectPriority,
    DefectSeverity,
    DefectStatus,
    DuplicateCandidate,
    DuplicateStatus,
    UserRole,
)
from backend.services.duplicate_detection_service import DuplicateDetectionService


def _create_defect_via_api(client, headers, **overrides):
    payload = {
        "title": "Payment gateway timeout on international checkout",
        "description": (
            "Submitting an international credit card checkout request hangs for "
            "60 seconds and fails with HTTP 504 gateway timeout."
        ),
        "steps_to_reproduce": "1. Add item to cart.\n2. Proceed to checkout.\n3. Submit card.",
        "expected_result": "Payment completes within 3 seconds and shows confirmation.",
        "actual_result": "Checkout hangs and fails with HTTP 504 ERR_PAYMENT_TIMEOUT.",
        "environment": "Windows 11 / Chrome 124 / Staging",
        "module": "PaymentProcessing",
        "severity": DefectSeverity.CRITICAL.value,
        "priority": DefectPriority.P1.value,
    }
    payload.update(overrides)
    res = client.post("/api/v1/defects", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


# ==============================================================================
# TC-AI-DUP-001: Known Duplicate Ranks Highly
# ==============================================================================
def test_tc_ai_dup_001_known_duplicate_ranks_highly(client, make_user, auth_headers):
    """TC-AI-DUP-001: Known duplicate ranks first with high score and full explanation."""
    reporter = make_user(username="dup001_reporter", role=UserRole.REPORTER)
    headers = auth_headers(reporter)

    source = _create_defect_via_api(client, headers)
    known_dup = _create_defect_via_api(
        client,
        headers,
        title="International checkout times out at payment gateway",
        description=(
            "International credit card payment submission hangs in checkout and "
            "raises HTTP 504 gateway timeout error."
        ),
        actual_result="Payment gateway returns HTTP 504 ERR_PAYMENT_TIMEOUT after 60s.",
        module="PaymentProcessing",
    )
    other = _create_defect_via_api(
        client,
        headers,
        title="Footer copyright year shows outdated value on settings page",
        description=(
            "The static footer copyright banner displays an outdated year string "
            "on the user preferences screen."
        ),
        steps_to_reproduce="1. Open settings.\n2. Scroll to footer.",
        expected_result="Current copyright year is rendered in the footer.",
        actual_result="Old copyright year text is displayed in the footer.",
        module="StaticUI",
        severity=DefectSeverity.TRIVIAL.value,
        priority=DefectPriority.P4.value,
    )

    analyze_res = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze",
        headers=headers,
    )
    assert analyze_res.status_code == 200, analyze_res.text
    data = analyze_res.json()

    assert data["source_defect_id"] == source["id"]
    assert data["total_evaluated"] == 2
    assert len(data["candidates"]) == 2

    top_candidate = data["candidates"][0]
    assert top_candidate["rank"] == 1
    assert top_candidate["candidate_defect_id"] == known_dup["id"]
    assert top_candidate["similarity_score"] >= data["threshold"]
    assert top_candidate["meets_threshold"] is True
    assert top_candidate["confirmed_status"] == DuplicateStatus.CANDIDATE.value

    explanation = top_candidate["explanation"]
    assert explanation["matching_module"] is True
    assert "HTTP_504" in explanation["shared_error_codes"]
    assert "ERR_PAYMENT_TIMEOUT" in explanation["shared_error_codes"]
    assert len(explanation["shared_keywords"]) > 0
    assert explanation["text_similarity"] > 0.3

    # Verify GET retrieves the exact persisted ranking
    get_res = client.get(f"/api/v1/defects/{source['id']}/duplicates", headers=headers)
    assert get_res.status_code == 200
    retrieved = get_res.json()
    assert [c["candidate_defect_id"] for c in retrieved] == [known_dup["id"], other["id"]]
    assert retrieved[0]["rank"] == 1


# ==============================================================================
# TC-AI-DUP-002: Unrelated Defect Ranks Low
# ==============================================================================
def test_tc_ai_dup_002_unrelated_defect_ranks_low(client, make_user, auth_headers):
    """TC-AI-DUP-002: Unrelated candidate scores low, falls below threshold, and ranks behind similar defect."""
    reporter = make_user(username="dup002_reporter", role=UserRole.REPORTER)
    headers = auth_headers(reporter)

    source = _create_defect_via_api(client, headers)
    similar = _create_defect_via_api(
        client,
        headers,
        title="Checkout payment gateway timeout during international card charge",
        description=(
            "Processing international card payments in checkout triggers HTTP 504 "
            "gateway timeout with ERR_PAYMENT_TIMEOUT."
        ),
        actual_result="Gateway fails with HTTP 504 ERR_PAYMENT_TIMEOUT.",
        module="PaymentProcessing",
    )
    unrelated = _create_defect_via_api(
        client,
        headers,
        title="Dark mode toggle button alignment shifted on mobile profile view",
        description=(
            "The theme switch control overlaps the avatar badge by four pixels "
            "when viewed on narrow portrait screens."
        ),
        steps_to_reproduce="1. Open profile.\n2. Resize viewport to 375px width.",
        expected_result="Theme toggle aligns cleanly beside avatar label.",
        actual_result="Toggle overlaps avatar border without error codes.",
        module="ThemePreferences",
        severity=DefectSeverity.TRIVIAL.value,
        priority=DefectPriority.P4.value,
    )

    res = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze?top_n=10",
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    candidates = data["candidates"]
    assert len(candidates) == 2

    by_id = {c["candidate_defect_id"]: c for c in candidates}
    assert by_id[similar["id"]]["rank"] < by_id[unrelated["id"]]["rank"]

    unrelated_entry = by_id[unrelated["id"]]
    assert unrelated_entry["similarity_score"] < data["threshold"]
    assert unrelated_entry["meets_threshold"] is False
    assert unrelated_entry["confirmed_status"] == DuplicateStatus.CANDIDATE.value
    assert unrelated_entry["confirmed_by"] is None
    assert unrelated_entry["explanation"]["matching_module"] is False


# ==============================================================================
# TC-AI-DUP-003: Keyword-Overlap Near-Miss Does Not Auto-Mark Duplicate
# ==============================================================================
def test_tc_ai_dup_003_keyword_overlap_near_miss_not_auto_duplicate(
    client, db_session, make_user, auth_headers
):
    """TC-AI-DUP-003: Same module + generic keyword overlap with distinct root cause stays CANDIDATE."""
    reporter = make_user(username="dup003_reporter", role=UserRole.REPORTER)
    headers = auth_headers(reporter)

    defect_a = _create_defect_via_api(
        client,
        headers,
        title="Authentication login token validation fails with expired JWT signature",
        description=(
            "User authentication login request fails during JWT token signature "
            "verification after clock skew exceeds allowed tolerance."
        ),
        steps_to_reproduce="1. Send login token.\n2. Validate JWT session header.",
        expected_result="Valid user authentication token succeeds cleanly.",
        actual_result="Authentication fails with HTTP 401 ERR_JWT_EXPIRED.",
        module="Authentication",
    )
    defect_b = _create_defect_via_api(
        client,
        headers,
        title="Authentication login lock screen fails when user enters wrong password",
        description=(
            "User authentication login endpoint fails to enforce account lockout "
            "cooldown counter after five consecutive invalid password attempts."
        ),
        steps_to_reproduce="1. Submit login password.\n2. Repeat invalid login five times.",
        expected_result="Account lockout triggers after five failed login attempts.",
        actual_result="Authentication returns HTTP 429 ERR_RATE_LIMIT_BYPASS.",
        module="Authentication",
    )

    res = client.post(
        f"/api/v1/defects/{defect_a['id']}/duplicates/analyze",
        headers=headers,
    )
    assert res.status_code == 200, res.text
    candidates = res.json()["candidates"]
    assert len(candidates) == 1

    near_miss = candidates[0]
    assert near_miss["candidate_defect_id"] == defect_b["id"]
    assert near_miss["similarity_score"] > 0.0
    assert near_miss["explanation"]["matching_module"] is True
    assert "authentication" in near_miss["explanation"]["shared_keywords"]
    assert near_miss["explanation"]["shared_error_codes"] == []
    # Guardrail invariant: regardless of score, never auto-marked duplicate
    assert near_miss["confirmed_status"] == DuplicateStatus.CANDIDATE.value

    refreshed_a = db_session.get(Defect, defect_a["id"])
    refreshed_b = db_session.get(Defect, defect_b["id"])
    assert refreshed_a.status == DefectStatus.OPEN.value
    assert refreshed_b.status == DefectStatus.OPEN.value


# ==============================================================================
# TC-AI-DUP-004: No Automatic Suppression or Closure
# ==============================================================================
def test_tc_ai_dup_004_no_automatic_suppression_or_closure(
    client, db_session, make_user, auth_headers
):
    """TC-AI-DUP-004: Even near-identical duplicates never block creation or mutate Defect."""
    reporter = make_user(username="dup004_reporter", role=UserRole.REPORTER)
    headers = auth_headers(reporter)

    original = _create_defect_via_api(client, headers)
    near_identical = _create_defect_via_api(client, headers)

    assert near_identical["id"] != original["id"]
    assert near_identical["status"] == DefectStatus.OPEN.value
    assert near_identical["version"] == 1

    res = client.post(
        f"/api/v1/defects/{near_identical['id']}/duplicates/analyze",
        headers=headers,
    )
    assert res.status_code == 200
    top = res.json()["candidates"][0]
    assert top["similarity_score"] >= 0.99
    assert top["meets_threshold"] is True
    assert top["confirmed_status"] == DuplicateStatus.CANDIDATE.value

    # Verify authoritative Defect records remain untouched
    for d_id in (original["id"], near_identical["id"]):
        defect_obj = db_session.get(Defect, d_id)
        assert defect_obj.status == DefectStatus.OPEN.value
        assert defect_obj.version == 1
        assert defect_obj.severity == DefectSeverity.CRITICAL.value
        assert defect_obj.priority == DefectPriority.P1.value
        assert defect_obj.module == "PaymentProcessing"


# ==============================================================================
# TC-AI-DUP-005: Unauthorized User Cannot Confirm Duplicate
# ==============================================================================
def test_tc_ai_dup_005_unauthorized_user_cannot_confirm_duplicate(
    client, db_session, make_user, auth_headers
):
    """TC-AI-DUP-005: Reporter and Developer are rejected with HTTP 403 on confirmation."""
    reporter = make_user(username="dup005_reporter", role=UserRole.REPORTER)
    developer = make_user(username="dup005_developer", role=UserRole.DEVELOPER)

    source = _create_defect_via_api(client, auth_headers(reporter))
    cand = _create_defect_via_api(client, auth_headers(reporter))

    analyze_res = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze",
        headers=auth_headers(reporter),
    )
    assert analyze_res.status_code == 200
    candidate_id = analyze_res.json()["candidates"][0]["id"]

    for user in (reporter, developer):
        res = client.post(
            f"/api/v1/duplicates/{candidate_id}/decision",
            json={
                "decision": DuplicateStatus.CONFIRMED_DUPLICATE.value,
                "confirmation_notes": "Unauthorized confirmation attempt.",
            },
            headers=auth_headers(user),
        )
        assert res.status_code == 403

    persisted = db_session.get(DuplicateCandidate, candidate_id)
    assert persisted.confirmed_status == DuplicateStatus.CANDIDATE.value
    assert persisted.confirmed_by is None

    dup_history = (
        db_session.execute(
            select(DefectHistory).where(
                DefectHistory.defect_id == source["id"],
                DefectHistory.action_type.in_(
                    [
                        AuditActionType.DUPLICATE_CONFIRMED.value,
                        AuditActionType.DUPLICATE_DISMISSED.value,
                    ]
                ),
            )
        )
        .scalars()
        .all()
    )
    assert dup_history == []


# ==============================================================================
# TC-AI-DUP-006: QA/Admin Confirmation Is Audited
# ==============================================================================
def test_tc_ai_dup_006_qa_admin_confirmation_is_audited(
    client, db_session, make_user, auth_headers
):
    """TC-AI-DUP-006: QA confirms and Admin dismisses with immutable DefectHistory and untouched Defect."""
    reporter = make_user(username="dup006_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="dup006_qa", role=UserRole.QA_TRIAGE)
    admin_user = make_user(username="dup006_admin", role=UserRole.ADMIN)

    source = _create_defect_via_api(client, auth_headers(reporter))
    cand_confirm = _create_defect_via_api(client, auth_headers(reporter))
    cand_dismiss = _create_defect_via_api(
        client,
        auth_headers(reporter),
        title="Payment gateway retry log wording minor formatting issue",
        description=(
            "Payment gateway logs emit slightly inconsistent spacing when checkout "
            "retries succeed normally."
        ),
        actual_result="Retry log line has double space.",
        severity=DefectSeverity.MINOR.value,
        priority=DefectPriority.P3.value,
    )

    analyze_res = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze",
        headers=auth_headers(qa_user),
    )
    assert analyze_res.status_code == 200
    by_cand_defect = {
        c["candidate_defect_id"]: c["id"] for c in analyze_res.json()["candidates"]
    }

    # QA confirms first candidate
    confirm_res = client.post(
        f"/api/v1/duplicates/{by_cand_defect[cand_confirm['id']]}/decision",
        json={
            "decision": DuplicateStatus.CONFIRMED_DUPLICATE.value,
            "confirmation_notes": "Confirmed same gateway timeout root cause.",
        },
        headers=auth_headers(qa_user),
    )
    assert confirm_res.status_code == 200, confirm_res.text
    confirm_data = confirm_res.json()
    assert confirm_data["confirmed_status"] == DuplicateStatus.CONFIRMED_DUPLICATE.value
    assert confirm_data["confirmed_by"] == qa_user.id
    assert confirm_data["confirmed_at"] is not None
    assert confirm_data["confirmation_notes"] == "Confirmed same gateway timeout root cause."

    # Admin dismisses second candidate
    dismiss_res = client.post(
        f"/api/v1/duplicates/{by_cand_defect[cand_dismiss['id']]}/decision",
        json={
            "decision": DuplicateStatus.DISMISSED.value,
            "confirmation_notes": "Distinct cosmetic logging issue.",
        },
        headers=auth_headers(admin_user),
    )
    assert dismiss_res.status_code == 200, dismiss_res.text
    dismiss_data = dismiss_res.json()
    assert dismiss_data["confirmed_status"] == DuplicateStatus.DISMISSED.value
    assert dismiss_data["confirmed_by"] == admin_user.id
    assert dismiss_data["confirmed_at"] is not None

    # Source defect state and version must remain untouched
    db_session.expire_all()
    source_obj = db_session.get(Defect, source["id"])
    assert source_obj.status == DefectStatus.OPEN.value
    assert source_obj.version == 1

    # Verify immutable DefectHistory entries via API
    history_res = client.get(
        f"/api/v1/defects/{source['id']}/history",
        headers=auth_headers(reporter),
    )
    assert history_res.status_code == 200
    history = history_res.json()
    dup_events = [
        h
        for h in history
        if h["action_type"]
        in {
            AuditActionType.DUPLICATE_CONFIRMED.value,
            AuditActionType.DUPLICATE_DISMISSED.value,
        }
    ]
    assert len(dup_events) == 2
    assert dup_events[0]["action_type"] == AuditActionType.DUPLICATE_CONFIRMED.value
    assert dup_events[0]["changed_by_user_id"] == qa_user.id
    assert dup_events[0]["old_value"] == DuplicateStatus.CANDIDATE.value
    assert dup_events[0]["new_value"] == DuplicateStatus.CONFIRMED_DUPLICATE.value
    assert dup_events[0]["version_snapshot"] == 1

    assert dup_events[1]["action_type"] == AuditActionType.DUPLICATE_DISMISSED.value
    assert dup_events[1]["changed_by_user_id"] == admin_user.id
    assert dup_events[1]["new_value"] == DuplicateStatus.DISMISSED.value
    assert dup_events[1]["version_snapshot"] == 1


# ==============================================================================
# Supplementary Verification Tests (Issue #35)
# ==============================================================================
def test_duplicate_double_decision_guard_and_reanalysis_preservation(
    client, db_session, make_user, auth_headers
):
    """Verify second decision returns 409, human decisions survive re-analysis, and stale CANDIDATE rows clean up."""
    reporter = make_user(username="dup_sup_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="dup_sup_qa", role=UserRole.QA_TRIAGE)

    source = _create_defect_via_api(client, auth_headers(reporter))
    cand1 = _create_defect_via_api(client, auth_headers(reporter))
    cand2 = _create_defect_via_api(
        client,
        auth_headers(reporter),
        title="Unrelated caching defect in report exporter",
        description="CSV report exporter caches stale column headers across exports.",
        steps_to_reproduce="1. Export report A.\n2. Export report B.",
        expected_result="Headers match report B.",
        actual_result="Headers show report A.",
        module="Reporting",
    )

    # First run with top_n=2 persists both
    res1 = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze?top_n=2",
        headers=auth_headers(qa_user),
    )
    assert res1.status_code == 200
    rows1 = {c["candidate_defect_id"]: c for c in res1.json()["candidates"]}
    assert set(rows1.keys()) == {cand1["id"], cand2["id"]}

    # QA confirms cand1
    first_dec = client.post(
        f"/api/v1/duplicates/{rows1[cand1['id']]['id']}/decision",
        json={"decision": DuplicateStatus.CONFIRMED_DUPLICATE.value, "confirmation_notes": "Initial"},
        headers=auth_headers(qa_user),
    )
    assert first_dec.status_code == 200

    # Double decision attempt rejected with 409 Conflict
    second_dec = client.post(
        f"/api/v1/duplicates/{rows1[cand1['id']]['id']}/decision",
        json={"decision": DuplicateStatus.DISMISSED.value, "confirmation_notes": "Overwrite"},
        headers=auth_headers(qa_user),
    )
    assert second_dec.status_code == 409

    # Re-analyze with top_n=1: cand2 (undecided CANDIDATE) is cleaned up, cand1 decision preserved
    res2 = client.post(
        f"/api/v1/defects/{source['id']}/duplicates/analyze?top_n=1",
        headers=auth_headers(qa_user),
    )
    assert res2.status_code == 200
    assert len(res2.json()["candidates"]) == 1
    assert res2.json()["candidates"][0]["confirmed_status"] == DuplicateStatus.CONFIRMED_DUPLICATE.value
    assert res2.json()["candidates"][0]["confirmation_notes"] == "Initial"

    remaining = (
        db_session.query(DuplicateCandidate)
        .filter(DuplicateCandidate.source_defect_id == source["id"])
        .all()
    )
    assert len(remaining) == 1
    assert remaining[0].candidate_defect_id == cand1["id"]


def test_duplicate_endpoints_validation_404_401_and_error_code_rules(
    client, make_user, auth_headers
):
    """Verify 401/404/422 edge cases, self-exclusion, tie-breaking, and conservative error code parsing."""
    reporter = make_user(username="dup_edge_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="dup_edge_qa", role=UserRole.QA_TRIAGE)

    # 401 unauthenticated
    assert client.post("/api/v1/defects/DEF-1001/duplicates/analyze").status_code == 401
    assert client.get("/api/v1/defects/DEF-1001/duplicates").status_code == 401
    assert (
        client.post(
            "/api/v1/duplicates/1/decision",
            json={"decision": "DISMISSED"},
        ).status_code
        == 401
    )

    # 404 unknown defect / candidate
    assert (
        client.post(
            "/api/v1/defects/DEF-99999/duplicates/analyze",
            headers=auth_headers(reporter),
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/defects/DEF-99999/duplicates",
            headers=auth_headers(reporter),
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/duplicates/99999/decision",
            json={"decision": "DISMISSED"},
            headers=auth_headers(qa_user),
        ).status_code
        == 404
    )

    d1 = _create_defect_via_api(client, auth_headers(reporter))
    # Invalid top_n / threshold rejected (422)
    assert (
        client.post(
            f"/api/v1/defects/{d1['id']}/duplicates/analyze?top_n=0",
            headers=auth_headers(reporter),
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/defects/{d1['id']}/duplicates/analyze?threshold=1.5",
            headers=auth_headers(reporter),
        ).status_code
        == 422
    )

    # Source defect excluded from its own ranking; tie-breaking deterministic
    d2 = _create_defect_via_api(client, auth_headers(reporter))
    d3 = _create_defect_via_api(client, auth_headers(reporter))
    res = client.post(
        f"/api/v1/defects/{d1['id']}/duplicates/analyze",
        headers=auth_headers(reporter),
    )
    assert res.status_code == 200
    cand_ids = [c["candidate_defect_id"] for c in res.json()["candidates"]]
    assert d1["id"] not in cand_ids
    assert cand_ids == sorted([d2["id"], d3["id"]])

    # Conservative error-code extraction: ignore ticket/user/build numbers
    fake_defect = Defect(
        id="DEF-ERR-1",
        title="Processed ticket 500 for user 401 on build 503",
        description="Verified TimeoutError and HTTP 504 with ERR_GATEWAY_DOWN.",
        steps_to_reproduce="1. Run job.\n2. Check log.",
        expected_result="Job succeeds.",
        actual_result="Throws TimeoutError.",
        environment="Linux",
        module="Core",
        reporter_id=reporter.id,
    )
    extracted = DuplicateDetectionService.extract_error_codes(fake_defect)
    assert "HTTP_504" in extracted
    assert "ERR_GATEWAY_DOWN" in extracted
    assert "TIMEOUTERROR" in extracted
    assert "HTTP_500" not in extracted
    assert "HTTP_401" not in extracted
    assert "HTTP_503" not in extracted


def test_duplicate_error_code_weight_renormalization_vs_asymmetric_penalty(
    client, make_user, auth_headers
):
    """Verify no-error-code renormalization vs full weighting when one defect has an error code."""
    reporter = make_user(username="dup_wgt_rep", role=UserRole.REPORTER)
    headers = auth_headers(reporter)

    no_code_src = _create_defect_via_api(
        client,
        headers,
        title="Profile avatar upload fails silently on large PNG files",
        description=(
            "Uploading a large PNG avatar image on the user profile page silently "
            "discards the selected file without feedback."
        ),
        steps_to_reproduce="1. Open profile.\n2. Upload 4MB PNG avatar.",
        expected_result="Avatar updates or shows file size warning.",
        actual_result="Avatar remains unchanged with no UI message.",
        module="UserProfile",
    )
    no_code_cand = _create_defect_via_api(
        client,
        headers,
        title="Profile avatar upload fails silently for big PNG image",
        description=(
            "Selecting a large PNG avatar picture in user profile silently ignores "
            "the uploaded file without displaying feedback."
        ),
        steps_to_reproduce="1. Open profile.\n2. Select 4MB PNG avatar.",
        expected_result="Avatar updates cleanly or displays size limit.",
        actual_result="Avatar stays unchanged without any message.",
        module="UserProfile",
    )
    one_code_cand = _create_defect_via_api(
        client,
        headers,
        title="Profile avatar upload fails silently for big PNG image",
        description=(
            "Selecting a large PNG avatar picture in user profile fails with "
            "HTTP 500 ERR_AVATAR_STORE."
        ),
        steps_to_reproduce="1. Open profile.\n2. Select 4MB PNG avatar.",
        expected_result="Avatar updates cleanly or displays size limit.",
        actual_result="Upload fails with HTTP 500 ERR_AVATAR_STORE.",
        module="UserProfile",
    )

    res = client.post(
        f"/api/v1/defects/{no_code_src['id']}/duplicates/analyze?top_n=5",
        headers=headers,
    )
    assert res.status_code == 200
    by_id = {c["candidate_defect_id"]: c for c in res.json()["candidates"]}

    both_no_code = by_id[no_code_cand["id"]]["explanation"]
    assert both_no_code["error_code_overlap"] == 0.0
    assert both_no_code["weights_applied"]["error_code_overlap"] == 0.0
    assert sum(both_no_code["weights_applied"].values()) == pytest.approx(1.0, abs=1e-3)

    one_with_code = by_id[one_code_cand["id"]]["explanation"]
    assert one_with_code["error_code_overlap"] == 0.0
    assert one_with_code["weights_applied"]["error_code_overlap"] == 0.15
    assert sum(one_with_code["weights_applied"].values()) == 1.0
    assert by_id[no_code_cand["id"]]["similarity_score"] > by_id[one_code_cand["id"]]["similarity_score"]
