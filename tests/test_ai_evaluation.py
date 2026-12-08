"""Tests for Version 2 empirical evaluation dataset, metrics, and harness.

Official Planned Test Cases (docs/test-plan.md & requirements-test-traceability.md):
- TC-AI-EVAL-001: Duplicate detection evaluation metrics
- TC-AI-EVAL-002: Triage classification accuracy metrics
- TC-AI-EVAL-003: Human override telemetry metrics
"""

import pytest
from pydantic import ValidationError

from backend.config import settings
from backend.models import (
    AIRecommendation,
    Defect,
    DefectPriority,
    DefectSeverity,
    RecommendationDecision,
    RecommendationStatus,
    UserRole,
)
from backend.schemas.ai_evaluation import (
    EvalDefectRecord,
    EvalDuplicatePair,
    EvalOversightDecision,
    EvaluationDataset,
)
from backend.schemas.ai_triage import AIRecommendationDecisionRequest
from backend.services.ai_evaluation import AIEvaluationService
from backend.services.ai_triage_service import AITriageService


# ==============================================================================
# TC-AI-EVAL-001: Duplicate Confusion Matrix & Classification Metrics
# ==============================================================================
def test_tc_ai_eval_001_duplicate_confusion_matrix_metrics():
    """TC-AI-EVAL-001: Compute TP, FP, TN, FN, Precision, Recall, F1, FPR on all 24 labeled pairs."""
    dataset = AIEvaluationService.load_dataset()
    assert len(dataset.defects) == 28
    assert len(dataset.duplicate_pairs) == 24

    categories = {p.category for p in dataset.duplicate_pairs}
    assert categories == {
        "obvious_duplicate",
        "obvious_non_duplicate",
        "near_duplicate",
        "keyword_trap",
        "same_module_unrelated",
        "paraphrased_duplicate",
    }

    result = AIEvaluationService.evaluate_duplicates(dataset)
    assert result.threshold == settings.AI_DUPLICATE_THRESHOLD == 0.35
    assert result.total_pairs == 24
    assert result.tp + result.fp + result.tn + result.fn == 24
    assert len(result.false_positives) == result.fp
    assert len(result.false_negatives) == result.fn

    expected_prec = round(result.tp / (result.tp + result.fp), 4)
    expected_rec = round(result.tp / (result.tp + result.fn), 4)
    raw_prec = result.tp / (result.tp + result.fp)
    raw_rec = result.tp / (result.tp + result.fn)
    expected_f1 = round((2 * raw_prec * raw_rec) / (raw_prec + raw_rec), 4)
    expected_fpr = round(result.fp / (result.fp + result.tn), 4)

    assert result.precision == pytest.approx(expected_prec, abs=1e-4)
    assert result.recall == pytest.approx(expected_rec, abs=1e-4)
    assert result.f1 == pytest.approx(expected_f1, abs=1e-4)
    assert result.false_positive_rate == pytest.approx(expected_fpr, abs=1e-4)

    for fp_item in result.false_positives:
        assert fp_item.ground_truth is False
        assert fp_item.prediction is True
        assert fp_item.similarity_score >= result.threshold
        assert fp_item.rationale

    for fn_item in result.false_negatives:
        assert fn_item.ground_truth is True
        assert fn_item.prediction is False
        assert fn_item.similarity_score < result.threshold
        assert fn_item.rationale


# ==============================================================================
# TC-AI-EVAL-002: Triage Classification Accuracy Metrics
# ==============================================================================
def test_tc_ai_eval_002_triage_classification_accuracy_metrics():
    """TC-AI-EVAL-002: Compute severity, priority, module, and exact-match accuracy for MockAIProvider."""
    dataset = AIEvaluationService.load_dataset()
    assert len(dataset.triage_cases) == 16

    result = AIEvaluationService.evaluate_triage(dataset)
    assert result.provider == "mock"
    assert result.model == "deterministic-mock-v1"
    assert result.total_cases == 16

    assert result.severity_accuracy == pytest.approx(result.severity_correct / 16, abs=1e-4)
    assert result.priority_accuracy == pytest.approx(result.priority_correct / 16, abs=1e-4)
    assert result.module_accuracy == pytest.approx(result.module_correct / 16, abs=1e-4)
    assert result.exact_match_accuracy == pytest.approx(
        result.exact_match_correct / 16, abs=1e-4
    )
    assert len(result.mismatches) == result.total_cases - result.exact_match_correct
    for mismatch in result.mismatches:
        assert (
            mismatch.expected_severity != mismatch.predicted_severity
            or mismatch.expected_priority != mismatch.predicted_priority
            or mismatch.expected_module.strip().lower()
            != mismatch.predicted_module.strip().lower()
        )


# ==============================================================================
# TC-AI-EVAL-003: Human Override & Oversight Metrics
# ==============================================================================
def test_tc_ai_eval_003_human_override_telemetry_metrics():
    """TC-AI-EVAL-003: Compute acceptance, modification, rejection, and override rates over decided items."""
    dataset = AIEvaluationService.load_dataset()
    assert len(dataset.oversight_decisions) == 10

    result = AIEvaluationService.evaluate_oversight(dataset.oversight_decisions)
    assert result.total_examples == 10
    assert result.accepted_count == 4
    assert result.modified_count == 3
    assert result.rejected_count == 2
    assert result.pending_count == 1
    assert result.decided_count == 9

    assert result.acceptance_rate == pytest.approx(4 / 9, abs=1e-4)
    assert result.modification_rate == pytest.approx(3 / 9, abs=1e-4)
    assert result.rejection_rate == pytest.approx(2 / 9, abs=1e-4)
    assert result.override_rate == pytest.approx(5 / 9, abs=1e-4)


# ==============================================================================
# Supplementary Evaluation Harness Tests
# ==============================================================================
def test_eval_zero_denominators_and_threshold_boundary_equality():
    """Verify zero-denominator safety and exact threshold equality prediction rule."""
    empty_oversight = AIEvaluationService.evaluate_oversight([])
    assert empty_oversight.decided_count == 0
    assert empty_oversight.acceptance_rate == 0.0
    assert empty_oversight.modification_rate == 0.0
    assert empty_oversight.rejection_rate == 0.0
    assert empty_oversight.override_rate == 0.0

    dataset = AIEvaluationService.load_dataset()
    # Force an extreme threshold above 1.0 -> tp=0, fp=0 -> precision=0.0, recall=0.0, f1=0.0, fpr=0.0
    strict_res = AIEvaluationService.evaluate_duplicates(dataset, threshold=1.01)
    assert strict_res.tp == 0
    assert strict_res.fp == 0
    assert strict_res.precision == 0.0
    assert strict_res.recall == 0.0
    assert strict_res.f1 == 0.0
    assert strict_res.false_positive_rate == 0.0

    # Threshold equality: find an actual pair score and pass threshold == score
    baseline_res = AIEvaluationService.evaluate_duplicates(dataset)
    sample_fn = baseline_res.false_negatives[0]
    boundary_dataset = EvaluationDataset(
        dataset_version="boundary-test",
        description="Threshold equality boundary check dataset.",
        defects=dataset.defects,
        duplicate_pairs=[
            EvalDuplicatePair(
                pair_id="BOUND-1",
                source_defect_id=sample_fn.source_defect_id,
                candidate_defect_id=sample_fn.candidate_defect_id,
                category=sample_fn.category,
                is_duplicate=True,
                rationale="Boundary equality test.",
            )
        ],
        triage_cases=dataset.triage_cases[:1],
        oversight_decisions=dataset.oversight_decisions[:1],
    )
    boundary_res = AIEvaluationService.evaluate_duplicates(
        boundary_dataset, threshold=sample_fn.similarity_score
    )
    assert boundary_res.tp == 1
    assert boundary_res.fn == 0


def test_eval_dataset_validation_empty_invalid_missing_and_self_pair():
    """Verify strict dataset validation rejects empty, malformed, missing-ref, and self-pair datasets."""
    valid_defect = EvalDefectRecord(
        id="D-1",
        title="Valid defect title for schema check",
        description="Detailed defect description exceeding thirty characters for schema check.",
        steps_to_reproduce="1. Step one.\n2. Step two.",
        expected_result="Expected outcome works.",
        actual_result="Actual outcome fails.",
        environment="Linux / Chrome",
        module="Core",
    )
    valid_defect_2 = valid_defect.model_copy(update={"id": "D-2"})

    # Empty collections rejected
    with pytest.raises(ValidationError):
        EvaluationDataset(
            dataset_version="1.0",
            description="Empty dataset test.",
            defects=[],
            duplicate_pairs=[],
            triage_cases=[],
            oversight_decisions=[],
        )

    # Self-referencing duplicate pair rejected
    with pytest.raises(ValidationError):
        EvalDuplicatePair(
            pair_id="P-SELF",
            source_defect_id="D-1",
            candidate_defect_id="D-1",
            category="obvious_duplicate",
            is_duplicate=True,
            rationale="Invalid self reference.",
        )

    # Missing defect reference rejected
    with pytest.raises(ValidationError):
        EvaluationDataset(
            dataset_version="1.0",
            description="Missing defect reference dataset.",
            defects=[valid_defect, valid_defect_2],
            duplicate_pairs=[
                EvalDuplicatePair(
                    pair_id="P-MISSING",
                    source_defect_id="D-1",
                    candidate_defect_id="D-MISSING",
                    category="obvious_duplicate",
                    is_duplicate=True,
                    rationale="Missing target defect.",
                )
            ],
            triage_cases=[
                {
                    "case_id": "T-1",
                    "defect_id": "D-1",
                    "expected_severity": "Major",
                    "expected_priority": "P2-High",
                    "expected_module": "Core",
                    "notes": "Valid triage note.",
                }
            ],
            oversight_decisions=[
                EvalOversightDecision(
                    decision_id="O-1",
                    defect_id="D-1",
                    decision="ACCEPT",
                    notes="Accepted.",
                )
            ],
        )


def test_eval_deterministic_repeatability_and_markdown_summary():
    """Verify repeated evaluation runs yield bit-identical metrics and valid Markdown output."""
    report_a = AIEvaluationService.run_evaluation()
    report_b = AIEvaluationService.run_evaluation()

    assert report_a == report_b
    assert report_a.duplicate_evaluation.tp == report_b.duplicate_evaluation.tp
    assert report_a.duplicate_evaluation.fp == report_b.duplicate_evaluation.fp
    assert report_a.duplicate_evaluation.tn == report_b.duplicate_evaluation.tn
    assert report_a.duplicate_evaluation.fn == report_b.duplicate_evaluation.fn
    assert report_a.triage_evaluation == report_b.triage_evaluation
    assert report_a.oversight_evaluation == report_b.oversight_evaluation

    summary_md = AIEvaluationService.format_markdown_summary(report_a)
    assert "Confusion Matrix" in summary_md
    assert "MockAIProvider Triage Baseline" in summary_md
    assert "Human Oversight Metrics" in summary_md


def test_eval_oversight_metrics_match_persisted_ai_recommendations(
    db_session, make_user, monkeypatch
):
    """Verify evaluation oversight rates match live AITriageService persisted telemetry."""
    monkeypatch.setattr(settings, "AI_ENABLED", True)
    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")

    reporter = make_user(username="eval_rep", role=UserRole.REPORTER)
    qa_user = make_user(username="eval_qa", role=UserRole.QA_TRIAGE)

    dataset = AIEvaluationService.load_dataset()
    rec_ids = []
    for idx, dec in enumerate(dataset.oversight_decisions):
        defect = Defect(
            id=f"DEF-EV-{idx + 1}",
            title=f"Evaluation telemetry defect {idx + 1}",
            description="Detailed evaluation defect description exceeding thirty characters.",
            steps_to_reproduce="1. Trigger issue.\n2. Observe failure.",
            expected_result="Expected behavior succeeds.",
            actual_result="Actual behavior fails with error.",
            environment="Windows 11 / Chrome / Staging",
            module="PaymentProcessing",
            severity=DefectSeverity.MINOR.value,
            priority=DefectPriority.P3.value,
            reporter_id=reporter.id,
        )
        db_session.add(defect)
        db_session.flush()

        rec = AITriageService.generate_recommendation(
            db=db_session, defect_id=defect.id, current_user=qa_user
        )
        rec_ids.append((rec.id, dec))

    for rec_id, dec in rec_ids:
        if dec.decision == "PENDING":
            continue
        if dec.decision == "ACCEPT":
            req = AIRecommendationDecisionRequest(
                decision=RecommendationDecision.ACCEPT, version=1
            )
        elif dec.decision == "MODIFY":
            req = AIRecommendationDecisionRequest(
                decision=RecommendationDecision.MODIFY,
                severity=dec.override_severity or DefectSeverity.BLOCKER,
                priority=dec.override_priority,
                version=1,
            )
        else:
            req = AIRecommendationDecisionRequest(decision=RecommendationDecision.REJECT)

        AITriageService.decide_recommendation(
            db=db_session, recommendation_id=rec_id, request=req, current_user=qa_user
        )

    telemetry = AITriageService.get_telemetry(db_session)
    expected = AIEvaluationService.evaluate_oversight(dataset.oversight_decisions)

    assert telemetry.total_recommendations == expected.total_examples
    assert telemetry.decided_count == expected.decided_count
    assert telemetry.pending_count == expected.pending_count
    assert telemetry.acceptance_rate == expected.acceptance_rate
    assert telemetry.modification_rate == expected.modification_rate
    assert telemetry.rejection_rate == expected.rejection_rate
    assert telemetry.override_rate == expected.override_rate
