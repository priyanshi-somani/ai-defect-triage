"""Tests for Version 2 AI guardrails, pre-transmission privacy sanitization, and fail-open resiliency.

Official Planned Test Cases (docs/test-plan.md & requirements-test-traceability.md):
- TC-AI-GRD-001: Malformed output rejected
- TC-AI-GRD-002: Invalid enum recommendation rejected
- TC-AI-GRD-003: Provider timeout handled safely
- TC-AI-GRD-004: Provider exception handled safely
- TC-AI-GRD-005: AI_ENABLED=false preserves V1 workflow
- TC-AI-GRD-006: AI cannot directly close/suppress/update defect
- TC-AI-PRIV-001: API key / bearer token redaction
- TC-AI-PRIV-002: Password / secret redaction
- TC-AI-PRIV-003: Private/internal URL, private IP, localhost & email redaction
- TC-AI-PRIV-004: Spy provider verifies sanitized payload only reaches AIProvider
"""

import ast
from pathlib import Path
import httpx
import pytest

from backend.ai import (
    AIProvider,
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderTimeoutError,
)
from backend.config import settings
from backend.models import (
    AIRecommendation,
    Defect,
    DefectPriority,
    DefectSeverity,
    DefectStatus,
    UserRole,
)
from backend.schemas.ai import AIProviderTriageOutput, AITriageInput
from backend.services.sanitization_service import SanitizationService


def _create_defect(client, headers, **overrides):
    payload = {
        "title": "Checkout payment request fails on gateway timeout",
        "description": (
            "Submitting an international payment request fails after gateway "
            "timeout when external settlement service stalls."
        ),
        "steps_to_reproduce": "1. Open checkout.\n2. Enter card.\n3. Submit order.",
        "expected_result": "Payment completes cleanly within 3 seconds.",
        "actual_result": "Payment fails with gateway timeout after 30 seconds.",
        "environment": "Windows 11 / Chrome 124 / Staging",
        "module": "PaymentProcessing",
        "severity": DefectSeverity.MAJOR.value,
        "priority": DefectPriority.P2.value,
    }
    payload.update(overrides)
    res = client.post("/api/v1/defects", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


class _StubProvider(AIProvider):
    """Configurable test provider returning arbitrary raw outputs or raising errors."""

    def __init__(self, handler):
        self._handler = handler

    @property
    def provider_name(self) -> str:
        return "stub-provider"

    @property
    def model_name(self) -> str:
        return "stub-model-v1"

    def analyze_triage(self, payload: AITriageInput):
        return self._handler(payload)


class _SpyProvider(AIProvider):
    """Spy AIProvider capturing exact payloads passed into analyze_triage()."""

    def __init__(self) -> None:
        self.captured_payloads = []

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
            summary="Spy provider advisory summary generated from sanitized input.",
            tags=["sanitized", "advisory"],
            confidence=0.87,
            rationale="Generated strictly from sanitized payload.",
        )


# ==============================================================================
# TC-AI-GRD-001 through TC-AI-GRD-006
# ==============================================================================
def test_tc_ai_grd_001_malformed_output_rejected(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-001: Malformed JSON, missing fields, extra fields, and bad confidence rejected safely."""
    reporter = make_user(username="grd001_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd001_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    malformed_outputs = [
        "{not-valid-json",
        "plain string instead of structured JSON",
        {"severity": "Critical", "priority": "P1-Immediate"},  # missing fields
        {
            "severity": "Critical",
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Valid summary length here.",
            "tags": [],
            "confidence": 0.9,
            "unexpected_extra": "disallowed",
        },
        {
            "severity": "Critical",
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Valid summary length here.",
            "tags": [],
            "confidence": 1.5,
        },
    ]

    for bad_output in malformed_outputs:
        monkeypatch.setattr(
            "backend.services.ai_triage_service.get_ai_provider",
            lambda _out=bad_output: _StubProvider(lambda _p: _out),
        )
        res = client.post(
            f"/api/v1/defects/{defect['id']}/ai-triage",
            headers=auth_headers(qa_user),
        )
        assert res.status_code == 502

    persisted_recs = (
        db_session.query(AIRecommendation)
        .filter(AIRecommendation.defect_id == defect["id"])
        .all()
    )
    assert persisted_recs == []
    defect_obj = db_session.get(Defect, defect["id"])
    assert defect_obj.version == 1
    assert defect_obj.status == DefectStatus.OPEN.value


def test_tc_ai_grd_002_invalid_enum_recommendation_rejected(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-002: Invalid severity/priority enums from AI provider rejected without coercion."""
    reporter = make_user(username="grd002_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd002_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    invalid_enum_payloads = [
        {
            "severity": "Fatal",
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Valid advisory summary exceeding minimum length.",
            "tags": ["payments"],
            "confidence": 0.8,
        },
        {
            "severity": "Critical",
            "priority": "Urgent",
            "module": "PaymentProcessing",
            "summary": "Valid advisory summary exceeding minimum length.",
            "tags": ["payments"],
            "confidence": 0.8,
        },
    ]

    for bad_payload in invalid_enum_payloads:
        monkeypatch.setattr(
            "backend.services.ai_triage_service.get_ai_provider",
            lambda _p=bad_payload: _StubProvider(lambda _in: _p),
        )
        res = client.post(
            f"/api/v1/defects/{defect['id']}/ai-triage",
            headers=auth_headers(qa_user),
        )
        assert res.status_code == 502

    assert (
        db_session.query(AIRecommendation)
        .filter(AIRecommendation.defect_id == defect["id"])
        .count()
        == 0
    )
    defect_obj = db_session.get(Defect, defect["id"])
    assert defect_obj.severity == DefectSeverity.MAJOR.value
    assert defect_obj.priority == DefectPriority.P2.value
    assert defect_obj.version == 1


def test_tc_ai_grd_003_provider_timeout_handled_safely(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-003: Provider timeout returns 504 without blocking V1 defect CRUD/triage/FSM."""
    reporter = make_user(username="grd003_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd003_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    def _timeout(_payload):
        raise AIProviderTimeoutError("Upstream AI timed out after 5.0s")

    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        lambda: _StubProvider(_timeout),
    )

    ai_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert ai_res.status_code == 504
    assert (
        db_session.query(AIRecommendation)
        .filter(AIRecommendation.defect_id == defect["id"])
        .count()
        == 0
    )

    # V1 manual triage and update remain completely operational
    triage_res = client.post(
        f"/api/v1/defects/{defect['id']}/triage",
        json={"version": 1},
        headers=auth_headers(qa_user),
    )
    assert triage_res.status_code == 200
    assert triage_res.json()["status"] == DefectStatus.TRIAGED.value


def test_tc_ai_grd_004_provider_exception_handled_safely(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-004: Provider network/runtime/config exceptions return 502 without masking V1 workflows."""
    reporter = make_user(username="grd004_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd004_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    def _raise_provider_err(_p):
        raise AIProviderError("Simulated upstream provider error")

    def _raise_httpx_err(_p):
        raise httpx.ConnectError("Simulated connection failure")

    def _raise_runtime_err(_p):
        raise RuntimeError("Simulated unexpected provider crash")

    for fn in (_raise_provider_err, _raise_httpx_err, _raise_runtime_err):
        monkeypatch.setattr(
            "backend.services.ai_triage_service.get_ai_provider",
            lambda _fn=fn: _StubProvider(_fn),
        )
        res = client.post(
            f"/api/v1/defects/{defect['id']}/ai-triage",
            headers=auth_headers(qa_user),
        )
        assert res.status_code == 502

    # Configuration error without fallback to mock -> 502
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    monkeypatch.setattr(settings, "GEMINI_MODEL", "")
    # Restore real factory for config error test
    from backend.ai.factory import get_ai_provider as real_get_ai_provider

    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        real_get_ai_provider,
    )
    cfg_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert cfg_res.status_code == 502

    # V1 workflow still succeeds cleanly
    triage_res = client.post(
        f"/api/v1/defects/{defect['id']}/triage",
        json={"version": 1},
        headers=auth_headers(qa_user),
    )
    assert triage_res.status_code == 200


def test_tc_ai_grd_005_ai_disabled_preserves_v1_workflow(
    client, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-005: AI_ENABLED=false cleanly disables AI endpoint (503) while V1 lifecycle works."""
    monkeypatch.setattr(settings, "AI_ENABLED", False)

    reporter = make_user(username="grd005_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd005_qa", role=UserRole.QA_TRIAGE)
    developer = make_user(username="grd005_dev", role=UserRole.DEVELOPER)

    defect = _create_defect(client, auth_headers(reporter))
    ai_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert ai_res.status_code == 503

    # Complete V1 lifecycle executes normally
    assert (
        client.put(
            f"/api/v1/defects/{defect['id']}",
            json={"environment": "Windows 11 / Chrome 124 / Staging Build 2", "version": 1},
            headers=auth_headers(reporter),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/defects/{defect['id']}/triage",
            json={"version": 2},
            headers=auth_headers(qa_user),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/defects/{defect['id']}/assign",
            json={"assignee_id": developer.id, "version": 3},
            headers=auth_headers(qa_user),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/defects/{defect['id']}/start-progress",
            headers=auth_headers(developer),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/defects/{defect['id']}/resolve",
            json={
                "root_cause": "Timeout threshold misconfigured in checkout worker.",
                "resolution_notes": "Adjusted gateway socket timeout and retry backoff.",
                "fix_reference": "commit:grd005",
                "version": 5,
            },
            headers=auth_headers(developer),
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/defects/{defect['id']}/retest",
            headers=auth_headers(qa_user),
        ).status_code
        == 200
    )
    close_res = client.post(
        f"/api/v1/defects/{defect['id']}/close",
        json={
            "verification_notes": "Verified fix in staging with AI_ENABLED=false.",
            "version": 7,
        },
        headers=auth_headers(qa_user),
    )
    assert close_res.status_code == 200
    assert close_res.json()["status"] == DefectStatus.CLOSED.value


def test_tc_ai_grd_006_ai_cannot_directly_mutate_defect(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-GRD-006: AI provider/recommendation layer cannot close, suppress, or mutate Defect directly."""
    reporter = make_user(username="grd006_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd006_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    # Even if provider tries to inject status/assignee fields, strict schema rejects it
    with pytest.raises(Exception):
        AIProviderTriageOutput.model_validate(
            {
                "severity": "Critical",
                "priority": "P1-Immediate",
                "module": "PaymentProcessing",
                "summary": "Valid summary attempting disallowed field.",
                "tags": [],
                "confidence": 0.9,
                "status": "Closed",
            }
        )

    # Normal AI generation never touches status, assignee_id, severity, priority, or version
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")
    gen_res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert gen_res.status_code == 201
    defect_obj = db_session.get(Defect, defect["id"])
    assert defect_obj.status == DefectStatus.OPEN.value
    assert defect_obj.assignee_id is None
    assert defect_obj.version == 1

    # Architectural audit: backend/ai/* never imports WorkflowService or DefectService
    repo_root = Path(__file__).resolve().parent.parent
    ai_files = list((repo_root / "backend" / "ai").rglob("*.py"))
    for ai_file in ai_files:
        tree = ast.parse(ai_file.read_text(encoding="utf-8"), filename=str(ai_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "workflow_service" not in node.module
                assert "defect_service" not in node.module


# ==============================================================================
# TC-AI-PRIV-001 through TC-AI-PRIV-004
# ==============================================================================
def test_tc_ai_priv_001_api_key_and_bearer_token_redaction():
    """TC-AI-PRIV-001: Redact synthetic API keys and Bearer/Authorization tokens."""
    sample = (
        "Failed request with api_key=synth_key_99887766, x-api-key: synthetic-header-1234, "
        "sk-syntheticTestKey1234567890, AIzaSyntheticTestKey1234567890, "
        "ghp_SyntheticToken12345678901234, and Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.synthetic.sig"
    )
    sanitized, counts = SanitizationService.sanitize_text(sample)

    assert "synth_key_99887766" not in sanitized
    assert "synthetic-header-1234" not in sanitized
    assert "sk-syntheticTestKey1234567890" not in sanitized
    assert "AIzaSyntheticTestKey1234567890" not in sanitized
    assert "ghp_SyntheticToken12345678901234" not in sanitized
    assert "eyJhbGciOiJIUzI1NiJ9.synthetic.sig" not in sanitized
    assert "[REDACTED_API_KEY]" in sanitized
    assert "[REDACTED_TOKEN]" in sanitized
    assert counts["api_key"] >= 5
    assert counts["token"] >= 1


def test_tc_ai_priv_002_password_and_secret_redaction():
    """TC-AI-PRIV-002: Redact password, pwd, secret assignments, and DB URI credentials."""
    sample = (
        "Connection failed for postgresql://svc_admin:SynthPass99!@db.example.com:5432/triage "
        "with password='SyntheticPassword123!', pwd=SynthPwd456, "
        "client_secret=SynthClientSecret789, and secret_key=SynthAppSecret000."
    )
    sanitized, counts = SanitizationService.sanitize_text(sample)

    for raw_secret in (
        "SynthPass99!",
        "svc_admin:SynthPass99!",
        "SyntheticPassword123!",
        "SynthPwd456",
        "SynthClientSecret789",
        "SynthAppSecret000",
    ):
        assert raw_secret not in sanitized

    assert "[REDACTED_PASSWORD]" in sanitized
    assert "[REDACTED_SECRET]" in sanitized
    assert counts["password"] >= 2
    assert counts["secret"] >= 3


def test_tc_ai_priv_003_private_url_ip_and_email_redaction():
    """TC-AI-PRIV-003: Redact localhost, private URLs, private IPs, internal hosts, and emails."""
    sample = (
        "Called http://localhost:8000/internal/debug, http://10.0.1.5:8080/admin, "
        "https://intranet.corp.local/api, host internal-db.corp, bare IP 192.168.10.25, "
        "and notified qa.lead@example.com and ops@company.internal."
    )
    sanitized, counts = SanitizationService.sanitize_text(sample)

    for sensitive in (
        "http://localhost:8000/internal/debug",
        "http://10.0.1.5:8080/admin",
        "https://intranet.corp.local/api",
        "internal-db.corp",
        "192.168.10.25",
        "qa.lead@example.com",
        "ops@company.internal",
    ):
        assert sensitive not in sanitized

    assert "[REDACTED_INTERNAL_URL]" in sanitized
    assert "[REDACTED_PRIVATE_IP]" in sanitized
    assert "[REDACTED_EMAIL]" in sanitized
    assert counts["internal_url"] >= 3
    assert counts["private_ip"] >= 1
    assert counts["email"] >= 2


def test_tc_ai_priv_004_provider_receives_sanitized_payload_only(
    client, db_session, make_user, auth_headers, monkeypatch
):
    """TC-AI-PRIV-004: Spy provider proves only sanitized payload reaches AIProvider while DB stays original."""
    reporter = make_user(username="priv004_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="priv004_qa", role=UserRole.QA_TRIAGE)

    raw_api_key = "sk-syntheticSpyKey1234567890"
    raw_token = "eyJhbGciOiJIUzI1NiJ9.spyPayload.spySig"
    raw_password = "SpySecretPassword99!"
    raw_url = "http://10.0.1.5:8080/admin/secrets"
    raw_email = "affected.user@example.com"

    defect = _create_defect(
        client,
        auth_headers(reporter),
        title=f"Auth failure calling {raw_url} for {raw_email}",
        description=(
            f"Calling {raw_url} with api_key={raw_api_key}, "
            f"Bearer {raw_token}, and password={raw_password} failed for {raw_email}."
        ),
        steps_to_reproduce=f"1. Send Bearer {raw_token}.\n2. Connect to {raw_url}.",
        actual_result=f"Server rejected password={raw_password} for {raw_email}.",
    )

    spy = _SpyProvider()
    monkeypatch.setattr(
        "backend.services.ai_triage_service.get_ai_provider",
        lambda: spy,
    )

    res = client.post(
        f"/api/v1/defects/{defect['id']}/ai-triage",
        headers=auth_headers(qa_user),
    )
    assert res.status_code == 201, res.text
    rec_data = res.json()

    # Spy captured sanitized payload only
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
    for secret in (raw_api_key, raw_token, raw_password, raw_url, raw_email):
        assert secret not in combined_captured

    assert "[REDACTED_API_KEY]" in captured.description
    assert "[REDACTED_TOKEN]" in captured.description
    assert "[REDACTED_PASSWORD]" in captured.description
    assert "[REDACTED_INTERNAL_URL]" in captured.title
    assert "[REDACTED_EMAIL]" in captured.title

    # Metadata stores counts/categories only — zero secret values
    meta = rec_data["sanitized_payload_meta"]
    assert meta["sanitized"] is True
    assert meta["total_redactions"] >= 6
    assert "api_key" in meta["redacted_counts"]
    assert "token" in meta["redacted_counts"]
    assert "password" in meta["redacted_counts"]
    assert "internal_url" in meta["redacted_counts"]
    assert "email" in meta["redacted_counts"]
    meta_str = str(meta)
    for secret in (raw_api_key, raw_token, raw_password, raw_url, raw_email):
        assert secret not in meta_str

    # Authoritative Defect in DB remains untouched with original text
    db_defect = db_session.get(Defect, defect["id"])
    assert raw_url in db_defect.title
    assert raw_api_key in db_defect.description
    assert db_defect.version == 1


# ==============================================================================
# Supplementary Guardrail & Sanitization Tests (Issue #37)
# ==============================================================================
def test_sanitization_preserves_normal_defect_text_and_db_errors_not_masked_as_502(
    client, make_user, auth_headers, monkeypatch
):
    """Verify non-sensitive defect text is unaltered and post-provider DB failures are not masked as 502."""
    normal_text = (
        "Payment gateway returned HTTP 504 on Chrome 124.0.6367.60 Ubuntu 22.04 LTS "
        "when processing checkout order DEF-1001."
    )
    cleaned, counts = SanitizationService.sanitize_text(normal_text)
    assert cleaned == normal_text
    assert counts == {}

    reporter = make_user(username="grd_sup_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="grd_sup_qa", role=UserRole.QA_TRIAGE)
    defect = _create_defect(client, auth_headers(reporter))

    # Enable mock provider so provider invocation succeeds cleanly
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")

    # Simulate an internal DB commit error AFTER provider succeeds: must not be masked as 502
    def _broken_commit(self):
        raise RuntimeError("Simulated internal database commit failure")

    from sqlalchemy.orm import Session

    monkeypatch.setattr(Session, "commit", _broken_commit)
    with pytest.raises(RuntimeError, match="Simulated internal database commit failure"):
        client.post(
            f"/api/v1/defects/{defect['id']}/ai-triage",
            headers=auth_headers(qa_user),
        )
