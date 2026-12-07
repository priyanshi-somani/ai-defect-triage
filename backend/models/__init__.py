"""Models package."""

from backend.models.enums import (
    UserRole,
    DefectStatus,
    DefectSeverity,
    DefectPriority,
    AuditActionType,
    RecommendationStatus,
    RecommendationDecision,
    DuplicateStatus,
)
from backend.models.user import User
from backend.models.defect import Defect
from backend.models.history import DefectHistory
from backend.models.ai_recommendation import AIRecommendation
from backend.models.duplicate_candidate import DuplicateCandidate

__all__ = [
    "UserRole",
    "DefectStatus",
    "DefectSeverity",
    "DefectPriority",
    "AuditActionType",
    "RecommendationStatus",
    "RecommendationDecision",
    "DuplicateStatus",
    "User",
    "Defect",
    "DefectHistory",
    "AIRecommendation",
    "DuplicateCandidate",
]
