"""Pydantic schemas for Version 2 deterministic duplicate detection and human confirmation."""

from datetime import datetime
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from backend.models.enums import DuplicateStatus


class DuplicateAnalyzeRequest(BaseModel):
    """Optional parameters for triggering duplicate candidate analysis."""

    model_config = ConfigDict(extra="forbid")

    top_n: Optional[int] = Field(
        default=None,
        ge=1,
        le=50,
        description="Maximum number of top-ranked candidates to persist and return (default AI_DUPLICATE_TOP_N).",
    )
    threshold: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Similarity threshold flagging likely duplicates via meets_threshold (default AI_DUPLICATE_THRESHOLD).",
    )


class DuplicateExplanation(BaseModel):
    """Explainable similarity breakdown persisted on each DuplicateCandidate."""

    matching_module: bool
    shared_keywords: List[str] = Field(default_factory=list)
    shared_error_codes: List[str] = Field(default_factory=list)
    text_similarity: float
    tfidf_cosine: float
    token_jaccard: float
    error_code_overlap: float
    module_match_score: float
    similarity_score: float
    meets_threshold: bool
    weights_applied: Dict[str, float] = Field(default_factory=dict)


class DuplicateCandidateResponse(BaseModel):
    """Ranked duplicate candidate record returned by analysis and retrieval endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    rank: int
    source_defect_id: str
    candidate_defect_id: str
    candidate_title: str
    candidate_module: str
    candidate_status: str
    similarity_score: float
    meets_threshold: bool
    explanation: DuplicateExplanation
    confirmed_status: DuplicateStatus
    confirmed_by: Optional[int] = None
    confirmation_notes: Optional[str] = None
    created_at: datetime
    confirmed_at: Optional[datetime] = None


class DuplicateAnalysisResponse(BaseModel):
    """Response payload summarizing a deterministic duplicate detection run."""

    source_defect_id: str
    threshold: float
    top_n: int
    total_evaluated: int
    candidates: List[DuplicateCandidateResponse] = Field(default_factory=list)


class DuplicateDecisionRequest(BaseModel):
    """Human confirmation or dismissal request for a DuplicateCandidate (FR-064, FR-065)."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["CONFIRMED_DUPLICATE", "DISMISSED"] = Field(
        ...,
        description="Explicit human decision: CONFIRMED_DUPLICATE or DISMISSED.",
    )
    confirmation_notes: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Optional human triage justification for the duplicate decision.",
    )

    @field_validator("confirmation_notes", mode="before")
    @classmethod
    def clean_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("confirmation_notes must be a string.")
        cleaned = value.strip()
        return cleaned or None
