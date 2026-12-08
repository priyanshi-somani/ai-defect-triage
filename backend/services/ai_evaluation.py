"""Offline deterministic evaluation harness for Version 2 AI capabilities.

Addresses Requirements:
- FR-083: Version-controlled labeled evaluation dataset across duplicate categories and triage labels.
- FR-084: Compute TP, FP, TN, FN, Precision, Recall, F1, FPR, triage classification accuracy,
  and human oversight decision/override metrics.
- FR-085: Produce actual empirical evaluation results and honest limitation reporting.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from backend.ai import AIProvider, MockAIProvider
from backend.config import settings
from backend.schemas.ai import AITriageInput
from backend.schemas.ai_evaluation import (
    CategoryMetricSummary,
    DuplicateCategory,
    DuplicateErrorItem,
    DuplicateEvaluationResult,
    EvalOversightDecision,
    EvaluationDataset,
    EvaluationReport,
    OversightEvaluationResult,
    TriageEvaluationResult,
    TriageMismatchItem,
)
from backend.services.duplicate_detection_service import DuplicateDetectionService
from backend.services.sanitization_service import SanitizationService

DEFAULT_EVAL_DATASET_PATH = (
    Path(__file__).resolve().parent.parent.parent / "tests" / "datasets" / "v2_eval_dataset.json"
)


class AIEvaluationService:
    """Offline deterministic evaluation harness reusing production DuplicateDetectionService & MockAIProvider."""

    @staticmethod
    def load_dataset(dataset_path: Optional[Path] = None) -> EvaluationDataset:
        """Load and strictly validate a labeled evaluation dataset JSON file."""
        path = Path(dataset_path) if dataset_path is not None else DEFAULT_EVAL_DATASET_PATH
        raw_data = json.loads(path.read_text(encoding="utf-8"))
        return EvaluationDataset.model_validate(raw_data)

    @staticmethod
    def evaluate_duplicates(
        dataset: EvaluationDataset,
        threshold: Optional[float] = None,
    ) -> DuplicateEvaluationResult:
        """Evaluate DuplicateDetectionService on labeled pairs using configured threshold."""
        effective_threshold = (
            float(threshold) if threshold is not None else settings.AI_DUPLICATE_THRESHOLD
        )
        defects_by_id = {d.id: d for d in dataset.defects}

        tp = 0
        fp = 0
        tn = 0
        fn = 0
        false_positives: List[DuplicateErrorItem] = []
        false_negatives: List[DuplicateErrorItem] = []
        cat_buckets: Dict[DuplicateCategory, Dict[str, int]] = {}

        for pair in dataset.duplicate_pairs:
            source = defects_by_id[pair.source_defect_id]
            candidate = defects_by_id[pair.candidate_defect_id]

            score, explanation = DuplicateDetectionService.score_candidate_pair(
                source=source,
                candidate=candidate,
                corpus=dataset.defects,
                threshold=effective_threshold,
            )
            predicted = score >= effective_threshold
            ground_truth = pair.is_duplicate

            bucket = cat_buckets.setdefault(
                pair.category,
                {"total": 0, "tp": 0, "fp": 0, "tn": 0, "fn": 0},
            )
            bucket["total"] += 1

            if predicted and ground_truth:
                tp += 1
                bucket["tp"] += 1
            elif predicted and not ground_truth:
                fp += 1
                bucket["fp"] += 1
                false_positives.append(
                    DuplicateErrorItem(
                        pair_id=pair.pair_id,
                        source_defect_id=pair.source_defect_id,
                        candidate_defect_id=pair.candidate_defect_id,
                        category=pair.category,
                        ground_truth=ground_truth,
                        prediction=predicted,
                        similarity_score=score,
                        threshold=effective_threshold,
                        explanation=explanation,
                        rationale=pair.rationale,
                    )
                )
            elif not predicted and not ground_truth:
                tn += 1
                bucket["tn"] += 1
            else:
                fn += 1
                bucket["fn"] += 1
                false_negatives.append(
                    DuplicateErrorItem(
                        pair_id=pair.pair_id,
                        source_defect_id=pair.source_defect_id,
                        candidate_defect_id=pair.candidate_defect_id,
                        category=pair.category,
                        ground_truth=ground_truth,
                        prediction=predicted,
                        similarity_score=score,
                        threshold=effective_threshold,
                        explanation=explanation,
                        rationale=pair.rationale,
                    )
                )

        raw_precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        raw_recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        raw_f1 = (
            (2.0 * raw_precision * raw_recall) / (raw_precision + raw_recall)
            if (raw_precision + raw_recall) > 0.0
            else 0.0
        )
        precision = round(raw_precision, 4)
        recall = round(raw_recall, 4)
        f1 = round(raw_f1, 4)
        false_positive_rate = round(fp / (fp + tn), 4) if (fp + tn) > 0 else 0.0

        by_category = [
            CategoryMetricSummary(category=cat, **counts)
            for cat, counts in sorted(cat_buckets.items(), key=lambda kv: kv[0])
        ]

        return DuplicateEvaluationResult(
            threshold=effective_threshold,
            total_pairs=len(dataset.duplicate_pairs),
            tp=tp,
            fp=fp,
            tn=tn,
            fn=fn,
            precision=precision,
            recall=recall,
            f1=f1,
            false_positive_rate=false_positive_rate,
            false_positives=false_positives,
            false_negatives=false_negatives,
            by_category=by_category,
        )

    @staticmethod
    def evaluate_triage(
        dataset: EvaluationDataset,
        provider: Optional[AIProvider] = None,
    ) -> TriageEvaluationResult:
        """Evaluate deterministic MockAIProvider baseline against triage ground-truth labels."""
        active_provider = provider if provider is not None else MockAIProvider()
        defects_by_id = {d.id: d for d in dataset.defects}

        severity_correct = 0
        priority_correct = 0
        module_correct = 0
        exact_match_correct = 0
        mismatches: List[TriageMismatchItem] = []

        for case in dataset.triage_cases:
            defect = defects_by_id[case.defect_id]
            raw_input = AITriageInput(
                defect_id=defect.id,
                title=defect.title,
                description=defect.description,
                steps_to_reproduce=defect.steps_to_reproduce,
                expected_result=defect.expected_result,
                actual_result=defect.actual_result,
                environment=defect.environment,
                module=defect.module,
            )
            sanitized_input, _ = SanitizationService.sanitize_triage_input(raw_input)
            prediction = active_provider.analyze_triage(sanitized_input)

            sev_ok = prediction.severity.value == case.expected_severity.value
            pri_ok = prediction.priority.value == case.expected_priority.value
            mod_ok = (
                prediction.module.strip().lower()
                == case.expected_module.strip().lower()
            )
            exact_ok = sev_ok and pri_ok and mod_ok

            if sev_ok:
                severity_correct += 1
            if pri_ok:
                priority_correct += 1
            if mod_ok:
                module_correct += 1
            if exact_ok:
                exact_match_correct += 1
            else:
                mismatches.append(
                    TriageMismatchItem(
                        case_id=case.case_id,
                        defect_id=case.defect_id,
                        expected_severity=case.expected_severity.value,
                        predicted_severity=prediction.severity.value,
                        expected_priority=case.expected_priority.value,
                        predicted_priority=prediction.priority.value,
                        expected_module=case.expected_module,
                        predicted_module=prediction.module,
                        notes=case.notes,
                    )
                )

        total = len(dataset.triage_cases)
        return TriageEvaluationResult(
            provider=active_provider.provider_name,
            model=active_provider.model_name,
            total_cases=total,
            severity_correct=severity_correct,
            priority_correct=priority_correct,
            module_correct=module_correct,
            exact_match_correct=exact_match_correct,
            severity_accuracy=round(severity_correct / total, 4) if total > 0 else 0.0,
            priority_accuracy=round(priority_correct / total, 4) if total > 0 else 0.0,
            module_accuracy=round(module_correct / total, 4) if total > 0 else 0.0,
            exact_match_accuracy=round(exact_match_correct / total, 4) if total > 0 else 0.0,
            mismatches=mismatches,
        )

    @staticmethod
    def evaluate_oversight(
        decisions: Sequence[EvalOversightDecision],
    ) -> OversightEvaluationResult:
        """Compute human acceptance, modification, rejection, and override rates over decided items."""
        accepted = sum(1 for d in decisions if d.decision == "ACCEPT")
        modified = sum(1 for d in decisions if d.decision == "MODIFY")
        rejected = sum(1 for d in decisions if d.decision == "REJECT")
        pending = sum(1 for d in decisions if d.decision == "PENDING")
        decided = accepted + modified + rejected

        if decided > 0:
            acceptance_rate = round(accepted / decided, 4)
            modification_rate = round(modified / decided, 4)
            rejection_rate = round(rejected / decided, 4)
            override_rate = round((modified + rejected) / decided, 4)
        else:
            acceptance_rate = 0.0
            modification_rate = 0.0
            rejection_rate = 0.0
            override_rate = 0.0

        return OversightEvaluationResult(
            total_examples=len(decisions),
            decided_count=decided,
            pending_count=pending,
            accepted_count=accepted,
            modified_count=modified,
            rejected_count=rejected,
            acceptance_rate=acceptance_rate,
            modification_rate=modification_rate,
            rejection_rate=rejection_rate,
            override_rate=override_rate,
        )

    @classmethod
    def run_evaluation(
        cls,
        dataset_path: Optional[Path] = None,
        threshold: Optional[float] = None,
        provider: Optional[AIProvider] = None,
    ) -> EvaluationReport:
        """Execute complete offline duplicate, triage baseline, and oversight evaluation."""
        dataset = cls.load_dataset(dataset_path)
        dup_res = cls.evaluate_duplicates(dataset=dataset, threshold=threshold)
        triage_res = cls.evaluate_triage(dataset=dataset, provider=provider)
        oversight_res = cls.evaluate_oversight(dataset.oversight_decisions)

        return EvaluationReport(
            dataset_version=dataset.dataset_version,
            defect_count=len(dataset.defects),
            duplicate_evaluation=dup_res,
            triage_evaluation=triage_res,
            oversight_evaluation=oversight_res,
        )

    @staticmethod
    def format_markdown_summary(report: EvaluationReport) -> str:
        """Render a concise deterministic Markdown summary of an EvaluationReport."""
        dup = report.duplicate_evaluation
        tri = report.triage_evaluation
        ovr = report.oversight_evaluation

        lines = [
            f"## Version 2 Evaluation Summary (`{report.dataset_version}`)",
            "",
            f"- **Defects in Corpus:** {report.defect_count}",
            f"- **Duplicate Pairs Evaluated:** {dup.total_pairs} (Configured Threshold: `{dup.threshold:.2f}`)",
            f"  - Confusion Matrix: `TP={dup.tp}`, `FP={dup.fp}`, `TN={dup.tn}`, `FN={dup.fn}`",
            f"  - Metrics: Precision=`{dup.precision:.4f}`, Recall=`{dup.recall:.4f}`, F1=`{dup.f1:.4f}`, FPR=`{dup.false_positive_rate:.4f}`",
            f"- **MockAIProvider Triage Baseline (`{tri.provider}` / `{tri.model}`):** {tri.total_cases} cases",
            f"  - Severity Accuracy=`{tri.severity_accuracy:.4f}`, Priority Accuracy=`{tri.priority_accuracy:.4f}`, Module Accuracy=`{tri.module_accuracy:.4f}`, Exact Match=`{tri.exact_match_accuracy:.4f}`",
            f"- **Human Oversight Metrics:** Total=`{ovr.total_examples}`, Decided=`{ovr.decided_count}`, Pending=`{ovr.pending_count}`",
            f"  - Acceptance=`{ovr.acceptance_rate:.4f}`, Modification=`{ovr.modification_rate:.4f}`, Rejection=`{ovr.rejection_rate:.4f}`, Override=`{ovr.override_rate:.4f}`",
        ]
        return "\n".join(lines)
