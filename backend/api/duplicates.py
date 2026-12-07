"""Duplicate defect detection and human confirmation API endpoints (Version 2)."""

from typing import List, Optional
from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from backend.auth_deps import get_current_user, require_roles
from backend.database import get_db
from backend.models.enums import UserRole
from backend.models.user import User
from backend.schemas.duplicate import (
    DuplicateAnalysisResponse,
    DuplicateAnalyzeRequest,
    DuplicateCandidateResponse,
    DuplicateDecisionRequest,
)
from backend.services.duplicate_detection_service import DuplicateDetectionService

router = APIRouter(tags=["duplicates"])


@router.post(
    "/defects/{defect_id}/duplicates/analyze",
    response_model=DuplicateAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze and rank potential duplicate defects deterministically",
)
def analyze_defect_duplicates(
    defect_id: str,
    request: Optional[DuplicateAnalyzeRequest] = Body(default=None),
    top_n: Optional[int] = Query(
        default=None,
        ge=1,
        le=50,
        description="Override maximum top-N candidates to persist and return",
    ),
    threshold: Optional[float] = Query(
        default=None,
        ge=0.0,
        le=1.0,
        description="Override similarity threshold used for meets_threshold flagging",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trigger deterministic lexical duplicate analysis without mutating defects (FR-061–FR-063)."""
    effective_top_n = top_n if top_n is not None else (request.top_n if request else None)
    effective_threshold = (
        threshold if threshold is not None else (request.threshold if request else None)
    )
    return DuplicateDetectionService.analyze_duplicates(
        db=db,
        defect_id=defect_id,
        top_n=effective_top_n,
        threshold=effective_threshold,
    )


@router.get(
    "/defects/{defect_id}/duplicates",
    response_model=List[DuplicateCandidateResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve persisted ranked duplicate candidates for a defect",
)
def get_defect_duplicates(
    defect_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve ranked DuplicateCandidate records for a target defect (FR-061, FR-062)."""
    return DuplicateDetectionService.get_duplicate_candidates(db=db, defect_id=defect_id)


@router.post(
    "/duplicates/{candidate_id}/decision",
    response_model=DuplicateCandidateResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm or dismiss a duplicate candidate (QA/Admin only)",
)
def decide_duplicate_candidate(
    candidate_id: int,
    request: DuplicateDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles([UserRole.QA_TRIAGE, UserRole.ADMIN])),
):
    """Persist human confirmation or dismissal of a duplicate candidate with audit log (FR-064, FR-065)."""
    return DuplicateDetectionService.decide_duplicate_candidate(
        db=db,
        candidate_id=candidate_id,
        request=request,
        current_user=current_user,
    )
