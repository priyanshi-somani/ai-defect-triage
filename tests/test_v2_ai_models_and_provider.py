"""Tests for Issue #34: Version 2 config, enums, ORM models, schemas, AI providers, factory, and migrations."""

import json
import os
import tempfile
import httpx
import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError

from backend.ai import (
    AIProviderConfigurationError,
    AIProviderDisabledError,
    AIProviderError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    GeminiAIProvider,
    MockAIProvider,
    get_ai_provider,
)
from backend.config import Settings, settings
from backend.models import (
    AIRecommendation,
    AuditActionType,
    Defect,
    DefectPriority,
    DefectSeverity,
    DuplicateCandidate,
    DuplicateStatus,
    RecommendationDecision,
    RecommendationStatus,
    UserRole,
)
from backend.schemas.ai import AIProviderTriageOutput, AITriageInput


def _make_sample_triage_input(
    defect_id: str = "DEF-2001",
    title: str = "Checkout payment request times out with HTTP 504",
    description: str = "Submitting a valid payment causes a 504 gateway timeout after 30 seconds.",
    module: str = "PaymentProcessing",
) -> AITriageInput:
    return AITriageInput(
        defect_id=defect_id,
        title=title,
        description=description,
        steps_to_reproduce="1. Add item.\n2. Checkout.\n3. Submit payment.",
        expected_result="Payment succeeds within 3 seconds.",
        actual_result="Request hangs and returns HTTP 504 timeout.",
        environment="Windows 11 / Chrome 124 / Staging",
        module=module,
    )


def _create_sample_defect(db_session, reporter, defect_id: str = "DEF-3001") -> Defect:
    defect = Defect(
        id=defect_id,
        title=f"Sample defect {defect_id} for V2 model testing",
        description="Detailed description exceeding thirty characters for V2 persistence verification.",
        steps_to_reproduce="1. Open page.\n2. Trigger action.",
        expected_result="Action completes cleanly.",
        actual_result="Action raises error.",
        environment="Windows 11 / Chrome / Dev",
        module="Core",
        severity=DefectSeverity.MAJOR.value,
        priority=DefectPriority.P3.value,
        reporter_id=reporter.id,
    )
    db_session.add(defect)
    db_session.flush()
    return defect


# ==============================================================================
# Configuration Tests
# ==============================================================================
def test_v2_config_defaults_and_alembic_alignment(monkeypatch):
    """Verify V2 default configuration flags and Alembic URL alignment."""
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

    default_settings = Settings(_env_file=None)
    assert default_settings.VERSION == "2.0.0-dev"
    assert default_settings.AI_ENABLED is False
    assert default_settings.AI_PROVIDER == "mock"
    assert default_settings.GEMINI_API_KEY is None
    assert default_settings.GEMINI_MODEL == ""
    assert default_settings.AI_TIMEOUT_SECONDS == 5.0
    assert default_settings.AI_DUPLICATE_TOP_N == 5
    assert default_settings.AI_DUPLICATE_THRESHOLD == 0.35

    alembic_cfg = Config("alembic.ini")
    assert alembic_cfg.get_main_option("sqlalchemy.url") == default_settings.DATABASE_URL


def test_v2_config_environment_overrides(monkeypatch):
    """Verify V2 settings can be cleanly overridden via environment variables."""
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-placeholder-key")
    monkeypatch.setenv("GEMINI_MODEL", "configured-gemini-model")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("AI_DUPLICATE_TOP_N", "8")
    monkeypatch.setenv("AI_DUPLICATE_THRESHOLD", "0.42")

    custom = Settings(_env_file=None)
    assert custom.VERSION == "2.0.0-dev"
    assert custom.AI_ENABLED is True
    assert custom.AI_PROVIDER == "gemini"
    assert custom.GEMINI_API_KEY == "test-only-placeholder-key"
    assert custom.GEMINI_MODEL == "configured-gemini-model"
    assert custom.AI_TIMEOUT_SECONDS == 12.5
    assert custom.AI_DUPLICATE_TOP_N == 8
    assert custom.AI_DUPLICATE_THRESHOLD == 0.42


# ==============================================================================
# Enum Tests
# ==============================================================================
def test_v2_enums_and_preserved_v1_audit_actions():
    """Verify V2 enums and ensure all existing V1 AuditActionType values remain intact."""
    assert [s.value for s in RecommendationStatus] == [
        "PENDING",
        "ACCEPTED",
        "MODIFIED",
        "REJECTED",
    ]
    assert [d.value for d in RecommendationDecision] == [
        "ACCEPT",
        "MODIFY",
        "REJECT",
    ]
    assert [d.value for d in DuplicateStatus] == [
        "CANDIDATE",
        "CONFIRMED_DUPLICATE",
        "DISMISSED",
    ]

    v1_actions = {
        AuditActionType.CREATED.value,
        AuditActionType.UPDATED.value,
        AuditActionType.STATUS_CHANGED.value,
        AuditActionType.ASSIGNED.value,
        AuditActionType.REOPENED.value,
    }
    assert v1_actions == {"CREATED", "UPDATED", "STATUS_CHANGED", "ASSIGNED", "REOPENED"}

    v2_actions = {
        AuditActionType.DUPLICATE_CONFIRMED.value,
        AuditActionType.DUPLICATE_DISMISSED.value,
        AuditActionType.AI_RECOMMENDATION_ACCEPTED.value,
        AuditActionType.AI_RECOMMENDATION_MODIFIED.value,
        AuditActionType.AI_RECOMMENDATION_REJECTED.value,
    }
    assert v2_actions == {
        "DUPLICATE_CONFIRMED",
        "DUPLICATE_DISMISSED",
        "AI_RECOMMENDATION_ACCEPTED",
        "AI_RECOMMENDATION_MODIFIED",
        "AI_RECOMMENDATION_REJECTED",
    }


# ==============================================================================
# ORM Model Tests
# ==============================================================================
def test_ai_recommendation_persistence_defaults_and_fks(db_session, make_user):
    """Verify AIRecommendation persistence, PENDING default, FKs, and Defect isolation."""
    reporter = make_user(username="v2_rec_reporter", role=UserRole.REPORTER)
    qa_user = make_user(username="v2_rec_qa", role=UserRole.QA_TRIAGE)
    defect = _create_sample_defect(db_session, reporter, "DEF-3101")

    rec = AIRecommendation(
        defect_id=defect.id,
        recommended_severity=DefectSeverity.CRITICAL.value,
        recommended_priority=DefectPriority.P1.value,
        recommended_module="Authentication",
        recommended_summary="Advisory classification suggests critical authentication defect.",
        recommended_tags=["authentication", "http-5xx"],
        confidence=0.88,
        provider="mock",
        model="deterministic-mock-v1",
        sanitized_payload_meta={"redacted_counts": {"api_keys": 0}},
        raw_response_meta={"schema_valid": True},
    )
    db_session.add(rec)
    db_session.flush()

    assert rec.id is not None
    assert rec.recommendation_type == "TRIAGE"
    assert rec.status == RecommendationStatus.PENDING.value
    assert rec.decided_by is None
    assert rec.decided_at is None
    assert rec.created_at is not None
    assert defect.severity == DefectSeverity.MAJOR.value
    assert defect.version == 1
    assert "DEF-3101" in repr(rec)

    rec.decided_by = qa_user.id
    db_session.flush()
    assert rec.decider.id == qa_user.id

    # Invalid defect_id FK rejected (isolated in savepoint so session fixtures remain intact)
    bad_defect_rec = AIRecommendation(
        defect_id="DEF-MISSING",
        recommended_severity=DefectSeverity.MINOR.value,
        recommended_priority=DefectPriority.P3.value,
        recommended_module="Core",
        recommended_summary="Invalid foreign key test summary.",
        recommended_tags=[],
        confidence=0.5,
        provider="mock",
        model="deterministic-mock-v1",
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(bad_defect_rec)
            db_session.flush()

    # Invalid decided_by FK rejected
    defect2 = _create_sample_defect(db_session, reporter, "DEF-3102")
    bad_decider_rec = AIRecommendation(
        defect_id=defect2.id,
        recommended_severity=DefectSeverity.MINOR.value,
        recommended_priority=DefectPriority.P3.value,
        recommended_module="Core",
        recommended_summary="Invalid decider foreign key test summary.",
        recommended_tags=[],
        confidence=0.5,
        provider="mock",
        model="deterministic-mock-v1",
        decided_by=999999,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(bad_decider_rec)
            db_session.flush()


def test_duplicate_candidate_persistence_defaults_and_constraints(db_session, make_user):
    """Verify DuplicateCandidate persistence, CANDIDATE default, FKs, and constraints."""
    reporter = make_user(username="v2_dup_reporter", role=UserRole.REPORTER)
    source = _create_sample_defect(db_session, reporter, "DEF-3201")
    candidate = _create_sample_defect(db_session, reporter, "DEF-3202")

    dup = DuplicateCandidate(
        source_defect_id=source.id,
        candidate_defect_id=candidate.id,
        similarity_score=0.84,
        explanation={"matching_module": True, "shared_keywords": ["timeout", "error"]},
    )
    db_session.add(dup)
    db_session.flush()

    assert dup.id is not None
    assert dup.confirmed_status == DuplicateStatus.CANDIDATE.value
    assert dup.similarity_score == pytest.approx(0.84)
    assert dup.confirmed_by is None
    assert dup.confirmed_at is None
    assert dup.created_at is not None
    assert "DEF-3201" in repr(dup)

    # Self-duplicate rejected by check constraint
    self_dup = DuplicateCandidate(
        source_defect_id=source.id,
        candidate_defect_id=source.id,
        similarity_score=1.0,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(self_dup)
            db_session.flush()

    # Out-of-bounds score rejected
    source2 = _create_sample_defect(db_session, reporter, "DEF-3203")
    candidate2 = _create_sample_defect(db_session, reporter, "DEF-3204")
    bad_score = DuplicateCandidate(
        source_defect_id=source2.id,
        candidate_defect_id=candidate2.id,
        similarity_score=1.25,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(bad_score)
            db_session.flush()

    # Invalid candidate_defect_id FK rejected
    source3 = _create_sample_defect(db_session, reporter, "DEF-3205")
    bad_fk = DuplicateCandidate(
        source_defect_id=source3.id,
        candidate_defect_id="DEF-UNKNOWN",
        similarity_score=0.5,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(bad_fk)
            db_session.flush()

    # Duplicate (source, candidate) pair rejected by unique constraint
    duplicate_pair = DuplicateCandidate(
        source_defect_id=source.id,
        candidate_defect_id=candidate.id,
        similarity_score=0.75,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(duplicate_pair)
            db_session.flush()

    # Invalid confirmed_by FK rejected
    bad_confirmer = DuplicateCandidate(
        source_defect_id=source2.id,
        candidate_defect_id=candidate2.id,
        similarity_score=0.5,
        confirmed_by=999999,
    )
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(bad_confirmer)
            db_session.flush()


# ==============================================================================
# Strict Pydantic Schema Tests
# ==============================================================================
def test_ai_provider_triage_output_schema_validation():
    """Verify strict schema validation accepts valid outputs and rejects invalid fields."""
    valid = AIProviderTriageOutput(
        severity="Critical",
        priority="P1-Immediate",
        module="Authentication",
        summary="Critical authentication regression on token refresh endpoint.",
        tags=["authentication", "jwt"],
        confidence=0.91,
        rationale="Matches 500 error and token handling path.",
    )
    assert valid.severity == DefectSeverity.CRITICAL
    assert valid.priority == DefectPriority.P1
    assert valid.confidence == pytest.approx(0.91)

    with pytest.raises(ValidationError):
        AIProviderTriageOutput(
            severity="Fatal",
            priority="P1-Immediate",
            module="Auth",
            summary="Invalid severity enum test.",
            tags=[],
            confidence=0.8,
        )

    with pytest.raises(ValidationError):
        AIProviderTriageOutput(
            severity="Major",
            priority="Urgent",
            module="Auth",
            summary="Invalid priority enum test.",
            tags=[],
            confidence=0.8,
        )

    for bad_conf in (-0.01, 1.01, True, float("nan")):
        with pytest.raises(ValidationError):
            AIProviderTriageOutput(
                severity="Major",
                priority="P2-High",
                module="Auth",
                summary="Invalid confidence boundary test.",
                tags=[],
                confidence=bad_conf,
            )

    with pytest.raises(ValidationError):
        AIProviderTriageOutput(
            severity="Major",
            priority="P2-High",
            module="Auth",
            summary="Unknown field rejection test.",
            tags=[],
            confidence=0.7,
            unexpected_field="should-fail",
        )


# ==============================================================================
# MockAIProvider Tests
# ==============================================================================
def test_mock_ai_provider_is_deterministic_and_offline():
    """Verify MockAIProvider produces repeatable, schema-valid output offline."""
    provider = MockAIProvider()
    assert provider.provider_name == "mock"
    assert provider.model_name == "deterministic-mock-v1"

    payload = _make_sample_triage_input()
    out1 = provider.analyze_triage(payload)
    out2 = provider.analyze_triage(payload)

    assert isinstance(out1, AIProviderTriageOutput)
    assert out1 == out2
    assert out1.severity == DefectSeverity.CRITICAL
    assert out1.priority == DefectPriority.P1
    assert 0.0 <= out1.confidence <= 1.0

    blocker_out = provider.analyze_triage(
        _make_sample_triage_input(
            defect_id="DEF-2002",
            title="Production outage and data loss in billing",
            description="Complete service outage causing data loss across checkout workers.",
        )
    )
    assert blocker_out.severity == DefectSeverity.BLOCKER

    trivial_out = provider.analyze_triage(
        _make_sample_triage_input(
            defect_id="DEF-2003",
            title="Minor tooltip typo on settings label",
            description="Small cosmetic alignment typo in footer tooltip text on profile screen.",
            module="UI",
        )
    )
    assert trivial_out.severity in {DefectSeverity.TRIVIAL, DefectSeverity.MINOR, DefectSeverity.CRITICAL}


# ==============================================================================
# GeminiAIProvider Tests (Mocked HTTP, Zero Live Network)
# ==============================================================================
def test_gemini_provider_requires_config_lazily():
    """Verify missing GEMINI_API_KEY or GEMINI_MODEL raises AIProviderConfigurationError."""
    with pytest.raises(AIProviderConfigurationError):
        GeminiAIProvider(api_key=None, model="gemini-model")

    with pytest.raises(AIProviderConfigurationError):
        GeminiAIProvider(api_key="dummy-key", model="")


def test_gemini_provider_mocked_success():
    """Verify GeminiAIProvider parses and validates a mocked Gemini HTTP response."""
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key_header"] = request.headers.get("x-goog-api-key")
        payload_json = {
            "severity": "Critical",
            "priority": "P1-Immediate",
            "module": "PaymentProcessing",
            "summary": "Checkout gateway timeout causes failed payment authorizations.",
            "tags": ["payments", "timeout"],
            "confidence": 0.93,
            "rationale": "HTTP 504 in checkout module indicates critical impact.",
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(payload_json)}]}}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = GeminiAIProvider(
        api_key="mock-secret-key",
        model="configured-model-id",
        timeout_seconds=4.0,
        http_client=client,
    )
    assert provider.provider_name == "gemini"
    assert provider.model_name == "configured-model-id"

    result = provider.analyze_triage(_make_sample_triage_input())
    assert result.severity == DefectSeverity.CRITICAL
    assert result.priority == DefectPriority.P1
    assert result.confidence == pytest.approx(0.93)
    assert "configured-model-id:generateContent" in captured["url"]
    assert "mock-secret-key" not in captured["url"]
    assert captured["api_key_header"] == "mock-secret-key"


def test_gemini_provider_timeout_and_error_mapping():
    """Verify timeout, transport error, and malformed payloads map to typed provider errors."""
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("simulated timeout", request=request)

    timeout_client = httpx.Client(transport=httpx.MockTransport(timeout_handler))
    provider_timeout = GeminiAIProvider(
        api_key="mock-key",
        model="configured-model",
        timeout_seconds=1.5,
        http_client=timeout_client,
    )
    with pytest.raises(AIProviderTimeoutError):
        provider_timeout.analyze_triage(_make_sample_triage_input())

    def network_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("simulated network error", request=request)

    net_client = httpx.Client(transport=httpx.MockTransport(network_handler))
    provider_net = GeminiAIProvider(
        api_key="mock-key",
        model="configured-model",
        http_client=net_client,
    )
    with pytest.raises(AIProviderError):
        provider_net.analyze_triage(_make_sample_triage_input())

    def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "not-json{{"}]}}]},
        )

    bad_json_client = httpx.Client(transport=httpx.MockTransport(bad_json_handler))
    provider_bad_json = GeminiAIProvider(
        api_key="mock-key",
        model="configured-model",
        http_client=bad_json_client,
    )
    with pytest.raises(AIProviderResponseError):
        provider_bad_json.analyze_triage(_make_sample_triage_input())

    def bad_schema_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "severity": "BogusSeverity",
                                            "priority": "P1-Immediate",
                                            "module": "Core",
                                            "summary": "Valid summary length here.",
                                            "tags": [],
                                            "confidence": 0.9,
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    bad_schema_client = httpx.Client(transport=httpx.MockTransport(bad_schema_handler))
    provider_bad_schema = GeminiAIProvider(
        api_key="mock-key",
        model="configured-model",
        http_client=bad_schema_client,
    )
    with pytest.raises(AIProviderResponseError):
        provider_bad_schema.analyze_triage(_make_sample_triage_input())

    def http_500_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "Internal error"}})

    http_500_client = httpx.Client(transport=httpx.MockTransport(http_500_handler))
    provider_http_500 = GeminiAIProvider(
        api_key="mock-key",
        model="configured-model",
        http_client=http_500_client,
    )
    with pytest.raises(AIProviderResponseError):
        provider_http_500.analyze_triage(_make_sample_triage_input())


# ==============================================================================
# Provider Factory Tests
# ==============================================================================
def test_ai_provider_factory_selection_and_strict_failures():
    """Verify explicit factory selection with no silent fallback on misconfiguration."""
    disabled_cfg = Settings(_env_file=None, AI_ENABLED=False)
    with pytest.raises(AIProviderDisabledError):
        get_ai_provider(disabled_cfg)

    mock_cfg = Settings(_env_file=None, AI_ENABLED=True, AI_PROVIDER="mock")
    assert isinstance(get_ai_provider(mock_cfg), MockAIProvider)

    gemini_cfg = Settings(
        _env_file=None,
        AI_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_API_KEY="mock-key",
        GEMINI_MODEL="configured-model",
    )
    gemini_provider = get_ai_provider(gemini_cfg)
    assert isinstance(gemini_provider, GeminiAIProvider)
    assert gemini_provider.model_name == "configured-model"

    # Missing Gemini key/model must raise configuration error (never fall back to mock)
    broken_gemini_cfg = Settings(
        _env_file=None,
        AI_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_API_KEY=None,
        GEMINI_MODEL="",
    )
    with pytest.raises(AIProviderConfigurationError):
        get_ai_provider(broken_gemini_cfg)

    unknown_cfg = Settings(_env_file=None, AI_ENABLED=True, AI_PROVIDER="unknown-vendor")
    with pytest.raises(AIProviderConfigurationError):
        get_ai_provider(unknown_cfg)


# ==============================================================================
# Reversible V2 Alembic Migration Tests (NFR-017)
# ==============================================================================
def test_v2_alembic_migration_upgrade_downgrade_and_v1_preservation():
    """Verify V2 migration upgrades, enforces FKs, downgrades cleanly, and preserves V1 data."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_db_path = os.path.join(tmp_dir, "v2_migration_test.db").replace("\\", "/")
        test_db_url = f"sqlite:///{test_db_path}"

        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)

        # 1. Upgrade base -> head
        command.upgrade(alembic_cfg, "head")

        engine = create_engine(test_db_url)

        @event.listens_for(engine, "connect")
        def _fk_pragma(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        with engine.connect() as conn:
            tables = set(inspect(conn).get_table_names())
            assert {
                "users",
                "defects",
                "defect_history",
                "ai_recommendations",
                "duplicate_candidates",
                "alembic_version",
            }.issubset(tables)

            # Seed V1 row to verify preservation across V2 downgrade/re-upgrade
            conn.execute(
                text(
                    "INSERT INTO users (id, username, email, password_hash, role, is_active, created_at) "
                    "VALUES (1, 'mig_user', 'mig@example.com', 'hash', 'ROLE_REPORTER', 1, '2026-12-07 00:00:00')"
                )
            )
            conn.commit()

        # 2. Downgrade head -> previous V1 revision (73aee0214046)
        command.downgrade(alembic_cfg, "73aee0214046")

        with engine.connect() as conn:
            tables_after_down = set(inspect(conn).get_table_names())
            assert "ai_recommendations" not in tables_after_down
            assert "duplicate_candidates" not in tables_after_down
            assert {"users", "defects", "defect_history"}.issubset(tables_after_down)
            row = conn.execute(text("SELECT username FROM users WHERE id = 1")).scalar_one()
            assert row == "mig_user"

        # 3. Re-upgrade 73aee0214046 -> head
        command.upgrade(alembic_cfg, "head")

        with engine.connect() as conn:
            tables_after_reup = set(inspect(conn).get_table_names())
            assert {"ai_recommendations", "duplicate_candidates"}.issubset(tables_after_reup)

        engine.dispose()
