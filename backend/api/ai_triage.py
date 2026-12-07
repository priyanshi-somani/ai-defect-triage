"""Advisory AI triage and human oversight API endpoints (Version 2)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from backend.auth_deps import get_current_user, require_roles
from backend.database import get_db
from backend.models.enums import UserRole
from backend.models.user import User
from backend.schemas.ai_triage import (
    AIRecommendationDecisionRequest,
    AIRecommendationDecisionResponse,
    AIRecommendationResponse,
    AITelemetryResponse,
)
from backend.schemas.defect import DefectConflictResponse
from backend.services.ai_triage_service import AITriageService

router = APIRouter(tags=["ai-triage"])


@router.post(
    "/defects/{defect_id}/ai-triage",
    response_model=AIRecommendationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate an advisory AI triage recommendation (QA/Admin only)",
)
def generate_ai_triage_recommendation(
    defect_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([UserRole.QA_TRIAGE, UserRole.ADMIN])),
):
    """Generate and persist a PENDING AIRecommendation without mutating Defect (FR-066–FR-068)."""
    return AITriageService.generate_recommendation(
        db=db,
        defect_id=defect_id,
        current_user=current_user,
    )


@router.get(
    "/defects/{defect_id}/ai-recommendations",
    response_model=List[AIRecommendationResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve persisted AI recommendations for a defect",
)
def list_defect_ai_recommendations(
    defect_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve advisory AI recommendations for a defect newest-first (FR-069)."""
    return AITriageService.get_recommendations_for_defect(db=db, defect_id=defect_id)


@router.post(
    "/ai-recommendations/{recommendation_id}/decision",
    response_model=AIRecommendationDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept, modify, or reject an AI recommendation (QA/Admin only)",
    responses={
        status.HTTP_409_CONFLICT: {
            "model": DefectConflictResponse,
            "description": "Double decision rejected or optimistic concurrency conflict detected (FR-071, FR-074).",
        }
    },
)
def decide_ai_recommendation(
    recommendation_id: int,
    request: AIRecommendationDecisionRequest,
    if_match: Optional[str] = Header(default=None, alias="If-Match"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([UserRole.QA_TRIAGE, UserRole.ADMIN])),
):
    """Execute human ACCEPT, MODIFY, or REJECT decision with OCC and audit logging (FR-070–FR-074)."""
    return AITriageService.decide_recommendation(
        db=db,
        recommendation_id=recommendation_id,
        request=request,
        current_user=current_user,
        if_match=if_match,
    )


@router.get(
    "/ai/telemetry",
    response_model=AITelemetryResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve aggregate human oversight decision telemetry",
)
def get_ai_telemetry(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return aggregate ACCEPT, MODIFY, and REJECT counts and decision rates (FR-069)."""
    return AITriageService.get_telemetry(db=db)
