"""Strict Pydantic schemas for Version 2 empirical evaluation dataset and metrics."""

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.models.enums import DefectPriority, DefectSeverity


DuplicateCategory = Literal[
    "obvious_duplicate",
    "obvious_non_duplicate",
    "near_duplicate",
    "keyword_trap",
    "same_module_unrelated",
    "paraphrased_duplicate",
]


class EvalDefectRecord(BaseModel):
    """Version-controlled defect record in the evaluation reference dataset."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=30)
    title: str = Field(..., min_length=10, max_length=200)
    description: str = Field(..., min_length=30)
    steps_to_reproduce: str = Field(..., min_length=10)
    expected_result: str = Field(..., min_length=10)
    actual_result: str = Field(..., min_length=10)
    environment: str = Field(..., min_length=1)
    module: str = Field(..., min_length=1, max_length=100)
    initial_severity: DefectSeverity = DefectSeverity.MAJOR
    initial_priority: DefectPriority = DefectPriority.P3


class EvalDuplicatePair(BaseModel):
    """Manually labeled duplicate / non-duplicate pair ground truth."""

    model_config = ConfigDict(extra="forbid")

    pair_id: str = Field(..., min_length=1)
    source_defect_id: str = Field(..., min_length=1)
    candidate_defect_id: str = Field(..., min_length=1)
    category: DuplicateCategory
    is_duplicate: bool
    rationale: str = Field(..., min_length=5)

    @model_validator(mode="after")
    def validate_distinct_defects(self):
        if self.source_defect_id == self.candidate_defect_id:
            raise ValueError(
                f"Duplicate pair '{self.pair_id}' cannot reference the same defect '{self.source_defect_id}'."
            )
        return self


class EvalTriageCase(BaseModel):
    """Manually labeled triage severity/priority/module ground truth."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(..., min_length=1)
    defect_id: str = Field(..., min_length=1)
    expected_severity: DefectSeverity
    expected_priority: DefectPriority
    expected_module: str = Field(..., min_length=1, max_length=100)
    notes: str = Field(..., min_length=5)


class EvalOversightDecision(BaseModel):
    """Scripted human oversight decision example for telemetry metric verification."""

    model_config = ConfigDict(extra="forbid")

    decision_id: str = Field(..., min_length=1)
    defect_id: str = Field(..., min_length=1)
    decision: Literal["ACCEPT", "MODIFY", "REJECT", "PENDING"]
    override_severity: Optional[DefectSeverity] = None
    override_priority: Optional[DefectPriority] = None
    override_module: Optional[str] = None
    notes: str = Field(..., min_length=3)


class EvaluationDataset(BaseModel):
    """Top-level validated evaluation dataset container."""

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(..., min_length=1)
    description: str = Field(..., min_length=10)
    defects: List[EvalDefectRecord] = Field(..., min_length=1)
    duplicate_pairs: List[EvalDuplicatePair] = Field(..., min_length=1)
    triage_cases: List[EvalTriageCase] = Field(..., min_length=1)
    oversight_decisions: List[EvalOversightDecision] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_uniqueness_and_referential_integrity(self):
        defect_ids = [d.id for d in self.defects]
        if len(defect_ids) != len(set(defect_ids)):
            raise ValueError("Dataset contains duplicate defect IDs.")
        defect_id_set = set(defect_ids)

        pair_ids = [p.pair_id for p in self.duplicate_pairs]
        if len(pair_ids) != len(set(pair_ids)):
            raise ValueError("Dataset contains duplicate pair_id values.")

        for pair in self.duplicate_pairs:
            if pair.source_defect_id not in defect_id_set:
                raise ValueError(
                    f"Duplicate pair '{pair.pair_id}' references unknown source_defect_id '{pair.source_defect_id}'."
                )
            if pair.candidate_defect_id not in defect_id_set:
                raise ValueError(
                    f"Duplicate pair '{pair.pair_id}' references unknown candidate_defect_id '{pair.candidate_defect_id}'."
                )

        triage_ids = [t.case_id for t in self.triage_cases]
        if len(triage_ids) != len(set(triage_ids)):
            raise ValueError("Dataset contains duplicate triage case_id values.")
        for t_case in self.triage_cases:
            if t_case.defect_id not in defect_id_set:
                raise ValueError(
                    f"Triage case '{t_case.case_id}' references unknown defect_id '{t_case.defect_id}'."
                )

        decision_ids = [o.decision_id for o in self.oversight_decisions]
        if len(decision_ids) != len(set(decision_ids)):
            raise ValueError("Dataset contains duplicate oversight decision_id values.")
        for dec in self.oversight_decisions:
            if dec.defect_id not in defect_id_set:
                raise ValueError(
                    f"Oversight decision '{dec.decision_id}' references unknown defect_id '{dec.defect_id}'."
                )

        return self


class DuplicateErrorItem(BaseModel):
    """Itemized false-positive or false-negative diagnostic entry."""

    pair_id: str
    source_defect_id: str
    candidate_defect_id: str
    category: DuplicateCategory
    ground_truth: bool
    prediction: bool
    similarity_score: float
    threshold: float
    explanation: Dict[str, Any]
    rationale: str


class CategoryMetricSummary(BaseModel):
    """Per-category pair evaluation summary."""

    category: DuplicateCategory
    total: int
    tp: int
    fp: int
    tn: int
    fn: int


class DuplicateEvaluationResult(BaseModel):
    """Confusion matrix and classification metrics for duplicate detection."""

    threshold: float
    total_pairs: int
    tp: int
    fp: int
    tn: int
    fn: int
    precision: float
    recall: float
    f1: float
    false_positive_rate: float
    false_positives: List[DuplicateErrorItem] = Field(default_factory=list)
    false_negatives: List[DuplicateErrorItem] = Field(default_factory=list)
    by_category: List[CategoryMetricSummary] = Field(default_factory=list)


class TriageMismatchItem(BaseModel):
    """Itemized mismatch where MockAIProvider prediction differed from ground truth."""

    case_id: str
    defect_id: str
    expected_severity: str
    predicted_severity: str
    expected_priority: str
    predicted_priority: str
    expected_module: str
    predicted_module: str
    notes: str


class TriageEvaluationResult(BaseModel):
    """Classification accuracy metrics for offline MockAIProvider baseline."""

    provider: str
    model: str
    total_cases: int
    severity_correct: int
    priority_correct: int
    module_correct: int
    exact_match_correct: int
    severity_accuracy: float
    priority_accuracy: float
    module_accuracy: float
    exact_match_accuracy: float
    mismatches: List[TriageMismatchItem] = Field(default_factory=list)


class OversightEvaluationResult(BaseModel):
    """Human oversight decision and override rate metrics."""

    total_examples: int
    decided_count: int
    pending_count: int
    accepted_count: int
    modified_count: int
    rejected_count: int
    acceptance_rate: float
    modification_rate: float
    rejection_rate: float
    override_rate: float


class EvaluationReport(BaseModel):
    """Complete Version 2 offline empirical evaluation report."""

    dataset_version: str
    defect_count: int
    duplicate_evaluation: DuplicateEvaluationResult
    triage_evaluation: TriageEvaluationResult
    oversight_evaluation: OversightEvaluationResult
