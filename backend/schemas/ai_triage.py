"""Pydantic schemas for Version 2 advisory AI triage and human oversight workflow."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.models.enums import (
    DefectPriority,
    DefectSeverity,
    RecommendationDecision,
    RecommendationStatus,
)
from backend.schemas.defect import DefectResponse


class AIRecommendationDecisionRequest(BaseModel):
    """Human oversight decision payload (ACCEPT, MODIFY, or REJECT) for an AIRecommendation."""

    model_config = ConfigDict(extra="forbid")

    decision: RecommendationDecision = Field(
        ...,
        description="Explicit human decision: ACCEPT, MODIFY, or REJECT.",
    )
    severity: Optional[DefectSeverity] = Field(
        default=None,
        description="Human override severity when decision is MODIFY.",
    )
    priority: Optional[DefectPriority] = Field(
        default=None,
        description="Human override priority when decision is MODIFY.",
    )
    module: Optional[str] = Field(
        default=None,
        description="Human override module (1-100 chars) when decision is MODIFY.",
    )
    decision_notes: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Optional human triage justification or rejection rationale.",
    )
    version: Optional[int] = Field(
        default=None,
        ge=1,
        description="Expected Defect concurrency version token (required via body or If-Match for ACCEPT/MODIFY).",
    )

    @field_validator("module", mode="before")
    @classmethod
    def validate_module(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("module must be a string.")
        cleaned = value.strip()
        if not cleaned or len(cleaned) > 100:
            raise ValueError("module must be between 1 and 100 characters.")
        return cleaned

    @field_validator("decision_notes", mode="before")
    @classmethod
    def clean_decision_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("decision_notes must be a string.")
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_modify_overrides(self):
        if self.decision == RecommendationDecision.MODIFY:
            if self.severity is None and self.priority is None and self.module is None:
                raise ValueError(
                    "MODIFY decision requires at least one human override among severity, priority, or module."
                )
        return self


class AIRecommendationResponse(BaseModel):
    """Serialized advisory AI recommendation record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    defect_id: str
    recommendation_type: str
    recommended_severity: DefectSeverity
    recommended_priority: DefectPriority
    recommended_module: str
    recommended_summary: str
    recommended_tags: List[str] = Field(default_factory=list)
    confidence: float
    provider: str
    model: str
    status: RecommendationStatus
    decided_severity: Optional[DefectSeverity] = None
    decided_priority: Optional[DefectPriority] = None
    decided_module: Optional[str] = None
    decision_notes: Optional[str] = None
    sanitized_payload_meta: Optional[dict] = None
    raw_response_meta: Optional[dict] = None
    created_at: datetime
    decided_at: Optional[datetime] = None
    decided_by: Optional[int] = None


class AIRecommendationDecisionResponse(BaseModel):
    """Response after executing a human ACCEPT, MODIFY, or REJECT decision."""

    recommendation: AIRecommendationResponse
    defect: DefectResponse


class ProviderTelemetrySummary(BaseModel):
    """Per-provider human oversight decision counts."""

    provider: str
    total: int
    pending: int
    accepted: int
    modified: int
    rejected: int


class AITelemetryResponse(BaseModel):
    """Aggregate human decision and override telemetry across AI recommendations."""

    total_recommendations: int
    pending_count: int
    accepted_count: int
    modified_count: int
    rejected_count: int
    decided_count: int
    acceptance_rate: float
    modification_rate: float
    rejection_rate: float
    override_rate: float
    by_provider: List[ProviderTelemetrySummary] = Field(default_factory=list)
