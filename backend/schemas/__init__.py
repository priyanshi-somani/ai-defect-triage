"""Schemas package."""

from backend.schemas.user import UserRegisterRequest, UserResponse
from backend.schemas.auth import UserLoginRequest, TokenResponse
from backend.schemas.defect import (
    DefectCreate,
    DefectUpdate,
    DefectResponse,
    PaginatedDefectResponse,
    DefectHistoryResponse,
    DefectTriageRequest,
    EvidenceValidationError,
    EvidenceValidationResponse,
    DefectTransitionRequest,
    DefectAssignRequest,
    DefectResolveRequest,
    DefectCloseRequest,
    DefectReopenRequest,
)
from backend.schemas.ai import (
    AITriageInput,
    AIProviderTriageOutput,
)
from backend.schemas.ai_triage import (
    AIRecommendationDecisionRequest,
    AIRecommendationDecisionResponse,
    AIRecommendationResponse,
    AITelemetryResponse,
    ProviderTelemetrySummary,
)
from backend.schemas.duplicate import (
    DuplicateAnalyzeRequest,
    DuplicateAnalysisResponse,
    DuplicateCandidateResponse,
    DuplicateDecisionRequest,
    DuplicateExplanation,
)

__all__ = [
    "UserRegisterRequest",
    "UserResponse",
    "UserLoginRequest",
    "TokenResponse",
    "DefectCreate",
    "DefectUpdate",
    "DefectResponse",
    "PaginatedDefectResponse",
    "DefectHistoryResponse",
    "DefectTriageRequest",
    "EvidenceValidationError",
    "EvidenceValidationResponse",
    "DefectTransitionRequest",
    "DefectAssignRequest",
    "DefectResolveRequest",
    "DefectCloseRequest",
    "DefectReopenRequest",
    "AITriageInput",
    "AIProviderTriageOutput",
    "AIRecommendationDecisionRequest",
    "AIRecommendationDecisionResponse",
    "AIRecommendationResponse",
    "AITelemetryResponse",
    "ProviderTelemetrySummary",
    "DuplicateAnalyzeRequest",
    "DuplicateAnalysisResponse",
    "DuplicateCandidateResponse",
    "DuplicateDecisionRequest",
    "DuplicateExplanation",
]
