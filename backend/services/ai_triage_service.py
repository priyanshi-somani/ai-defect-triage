"""Version 2 advisory AI triage and human oversight workflow service.

Addresses Requirements:
- FR-066: Advisory triage recommendation generation via AIProvider.
- FR-067: Separate AIRecommendation persistence initialized to PENDING.
- FR-068: Generation never mutates authoritative Defect fields or version.
- FR-069: Recommendation retrieval and aggregate human decision telemetry.
- FR-070–FR-074: Human ACCEPT / MODIFY / REJECT oversight, OCC protection,
  double-decision guard, and immutable DefectHistory audit records.
"""

from datetime import datetime, timezone
import json
import logging
from typing import Dict, List, Optional

from fastapi import HTTPException, status
import httpx
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.ai import (
    AIProviderConfigurationError,
    AIProviderDisabledError,
    AIProviderError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    get_ai_provider,
)
from backend.models.ai_recommendation import AIRecommendation
from backend.models.defect import Defect
from backend.models.enums import (
    AuditActionType,
    DefectPriority,
    DefectSeverity,
    RecommendationDecision,
    RecommendationStatus,
)
from backend.models.history import DefectHistory
from backend.models.user import User
from backend.schemas.ai import AIProviderTriageOutput, AITriageInput
from backend.schemas.ai_triage import (
    AIRecommendationDecisionRequest,
    AIRecommendationDecisionResponse,
    AIRecommendationResponse,
    AITelemetryResponse,
    ProviderTelemetrySummary,
)
from backend.schemas.defect import DefectResponse, DefectUpdate
from backend.services.defect_service import ConcurrencyConflictError, DefectService
from backend.services.sanitization_service import SanitizationService

logger = logging.getLogger("ai.triage.service")


class AITriageService:
    """Service orchestrating advisory AI recommendations and human oversight decisions."""

    @staticmethod
    def _resolve_required_version(
        body_version: Optional[int],
        if_match: Optional[str],
    ) -> int:
        """Resolve and validate mandatory concurrency token for ACCEPT and MODIFY."""
        header_version: Optional[int] = None
        if if_match is not None:
            header_version = DefectService.parse_if_match_version(if_match)
            if header_version is None or header_version < 1:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Invalid 'If-Match' concurrency version header.",
                )

        if body_version is None and header_version is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "An explicit concurrency token ('version' in request body or "
                    "'If-Match' header) is required for ACCEPT and MODIFY decisions."
                ),
            )

        if (
            body_version is not None
            and header_version is not None
            and body_version != header_version
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Conflicting concurrency tokens: body version ({body_version}) "
                    f"does not match If-Match header ({header_version})."
                ),
            )

        return body_version if body_version is not None else header_version  # type: ignore[return-value]

    @staticmethod
    def generate_recommendation(
        db: Session,
        defect_id: str,
        current_user: User,
    ) -> AIRecommendation:
        """Generate and persist a PENDING advisory recommendation without mutating Defect."""
        defect = db.query(Defect).filter(Defect.id == defect_id).first()
        if not defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Defect '{defect_id}' not found.",
            )

        try:
            provider = get_ai_provider()
        except AIProviderDisabledError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc
        except AIProviderConfigurationError as exc:
            logger.warning("AI_TRIAGE_CONFIG_ERROR: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider configuration is invalid or incomplete.",
            ) from exc

        raw_payload = AITriageInput(
            defect_id=defect.id,
            title=defect.title,
            description=defect.description,
            steps_to_reproduce=defect.steps_to_reproduce,
            expected_result=defect.expected_result,
            actual_result=defect.actual_result,
            environment=defect.environment,
            module=defect.module,
        )
        sanitized_payload, sanitization_meta = SanitizationService.sanitize_triage_input(
            raw_payload
        )

        # Provider boundary is untrusted: constrain error mapping strictly to provider
        # invocation and output schema validation so internal DB bugs are never masked.
        try:
            raw_output = provider.analyze_triage(sanitized_payload)
            if isinstance(raw_output, str):
                try:
                    parsed_output = json.loads(raw_output)
                except ValueError as exc:
                    raise AIProviderResponseError(
                        "AI provider returned malformed JSON."
                    ) from exc
                output = AIProviderTriageOutput.model_validate(parsed_output)
            else:
                output = AIProviderTriageOutput.model_validate(raw_output)
        except AIProviderTimeoutError as exc:
            logger.warning(
                "AI_TRIAGE_TIMEOUT: defect_id='%s' provider='%s'",
                defect.id,
                provider.provider_name,
            )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="AI provider request timed out.",
            ) from exc
        except (
            AIProviderConfigurationError,
            AIProviderResponseError,
            AIProviderError,
            ValidationError,
            httpx.HTTPError,
        ) as exc:
            logger.warning(
                "AI_TRIAGE_PROVIDER_ERROR: defect_id='%s' provider='%s' error_type='%s'",
                defect.id,
                provider.provider_name,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider returned an invalid response or upstream failure.",
            ) from exc
        except Exception as exc:
            logger.warning(
                "AI_TRIAGE_PROVIDER_UNEXPECTED_ERROR: defect_id='%s' provider='%s' error_type='%s'",
                defect.id,
                provider.provider_name,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider invocation failed unexpectedly.",
            ) from exc

        recommendation = AIRecommendation(
            defect_id=defect.id,
            recommendation_type="TRIAGE",
            recommended_severity=output.severity.value,
            recommended_priority=output.priority.value,
            recommended_module=output.module,
            recommended_summary=output.summary,
            recommended_tags=list(output.tags),
            confidence=output.confidence,
            provider=provider.provider_name,
            model=provider.model_name,
            status=RecommendationStatus.PENDING.value,
            sanitized_payload_meta=sanitization_meta,
            raw_response_meta=(
                {"rationale": output.rationale} if output.rationale is not None else None
            ),
        )
        db.add(recommendation)
        db.commit()
        db.refresh(recommendation)

        logger.info(
            "AI_RECOMMENDATION_CREATED: id=%d defect_id='%s' provider='%s' model='%s' by='%s'",
            recommendation.id,
            defect.id,
            provider.provider_name,
            provider.model_name,
            current_user.username,
        )
        return recommendation

    @staticmethod
    def get_recommendations_for_defect(
        db: Session,
        defect_id: str,
    ) -> List[AIRecommendation]:
        """Retrieve all persisted AIRecommendation rows for a defect newest-first."""
        defect = db.query(Defect).filter(Defect.id == defect_id).first()
        if not defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Defect '{defect_id}' not found.",
            )

        return (
            db.query(AIRecommendation)
            .filter(AIRecommendation.defect_id == defect_id)
            .order_by(AIRecommendation.created_at.desc(), AIRecommendation.id.desc())
            .all()
        )

    @classmethod
    def decide_recommendation(
        cls,
        db: Session,
        recommendation_id: int,
        request: AIRecommendationDecisionRequest,
        current_user: User,
        if_match: Optional[str] = None,
    ) -> AIRecommendationDecisionResponse:
        """Execute human ACCEPT, MODIFY, or REJECT decision atomically with audit trail."""
        recommendation = (
            db.query(AIRecommendation)
            .filter(AIRecommendation.id == recommendation_id)
            .first()
        )
        if not recommendation:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"AI recommendation '{recommendation_id}' not found.",
            )

        # Double-decision guard (FR-074)
        if recommendation.status != RecommendationStatus.PENDING.value:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"AI recommendation '{recommendation_id}' already has status "
                    f"'{recommendation.status}' and cannot be decided again."
                ),
            )

        defect = db.query(Defect).filter(Defect.id == recommendation.defect_id).first()
        if not defect:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Defect '{recommendation.defect_id}' not found.",
            )

        now_utc = datetime.now(timezone.utc)

        if request.decision == RecommendationDecision.REJECT:
            recommendation.status = RecommendationStatus.REJECTED.value
            recommendation.decided_by = current_user.id
            recommendation.decided_at = now_utc
            recommendation.decision_notes = request.decision_notes

            history = DefectHistory(
                defect_id=defect.id,
                changed_by_user_id=current_user.id,
                action_type=AuditActionType.AI_RECOMMENDATION_REJECTED.value,
                field_name=f"ai_recommendation:{recommendation.id}",
                old_value=(
                    f"PENDING ({recommendation.recommended_severity}, "
                    f"{recommendation.recommended_priority}, {recommendation.recommended_module})"
                ),
                new_value="REJECTED",
                version_snapshot=defect.version,
            )
            db.add(history)
            db.commit()
            db.refresh(recommendation)
            db.refresh(defect)

            logger.info(
                "AI_RECOMMENDATION_REJECTED: id=%d defect_id='%s' by='%s'",
                recommendation.id,
                defect.id,
                current_user.username,
            )
            return AIRecommendationDecisionResponse(
                recommendation=AIRecommendationResponse.model_validate(recommendation),
                defect=DefectResponse.model_validate(defect),
            )

        # ACCEPT or MODIFY requires explicit OCC token matching current Defect.version
        submitted_version = cls._resolve_required_version(request.version, if_match)

        if request.decision == RecommendationDecision.ACCEPT:
            target_severity_raw = recommendation.recommended_severity
            target_priority_raw = recommendation.recommended_priority
            target_module_raw = recommendation.recommended_module
            target_status = RecommendationStatus.ACCEPTED.value
            action_type = AuditActionType.AI_RECOMMENDATION_ACCEPTED.value
        else:
            target_severity_raw = (
                request.severity.value
                if request.severity is not None
                else recommendation.recommended_severity
            )
            target_priority_raw = (
                request.priority.value
                if request.priority is not None
                else recommendation.recommended_priority
            )
            target_module_raw = (
                request.module
                if request.module is not None
                else recommendation.recommended_module
            )
            target_status = RecommendationStatus.MODIFIED.value
            action_type = AuditActionType.AI_RECOMMENDATION_MODIFIED.value

        # Reuse V1 DefectUpdate validation rules & enum validation (FR-076)
        try:
            defect_update = DefectUpdate(
                severity=DefectSeverity(target_severity_raw),
                priority=DefectPriority(target_priority_raw),
                module=target_module_raw,
                version=submitted_version,
            )
        except (ValueError, ValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid authoritative triage value: {exc}",
            ) from exc

        try:
            # Reuse V1 OCC check, field mutation, and UPDATED delta audit records
            DefectService.apply_validated_field_updates(
                db=db,
                defect=defect,
                request=defect_update,
                current_user=current_user,
                submitted_version=submitted_version,
                commit=False,
            )

            recommendation.status = target_status
            recommendation.decided_severity = defect_update.severity.value  # type: ignore[union-attr]
            recommendation.decided_priority = defect_update.priority.value  # type: ignore[union-attr]
            recommendation.decided_module = defect_update.module
            recommendation.decision_notes = request.decision_notes
            recommendation.decided_by = current_user.id
            recommendation.decided_at = now_utc

            history = DefectHistory(
                defect_id=defect.id,
                changed_by_user_id=current_user.id,
                action_type=action_type,
                field_name=f"ai_recommendation:{recommendation.id}",
                old_value=(
                    f"AI({recommendation.recommended_severity}, "
                    f"{recommendation.recommended_priority}, {recommendation.recommended_module})"
                ),
                new_value=(
                    f"{target_status}({recommendation.decided_severity}, "
                    f"{recommendation.decided_priority}, {recommendation.decided_module})"
                ),
                version_snapshot=defect.version,
            )
            db.add(history)
            db.commit()
            db.refresh(recommendation)
            db.refresh(defect)
        except ConcurrencyConflictError:
            raise
        except Exception:
            db.rollback()
            raise

        logger.info(
            "%s: id=%d defect_id='%s' version=%d by='%s'",
            action_type,
            recommendation.id,
            defect.id,
            defect.version,
            current_user.username,
        )
        return AIRecommendationDecisionResponse(
            recommendation=AIRecommendationResponse.model_validate(recommendation),
            defect=DefectResponse.model_validate(defect),
        )

    @staticmethod
    def get_telemetry(db: Session) -> AITelemetryResponse:
        """Compute aggregate human decision/override telemetry from ai_recommendations."""
        rows = db.query(AIRecommendation.provider, AIRecommendation.status).all()

        total = len(rows)
        pending = 0
        accepted = 0
        modified = 0
        rejected = 0
        provider_buckets: Dict[str, Dict[str, int]] = {}

        for provider_name, rec_status in rows:
            bucket = provider_buckets.setdefault(
                provider_name,
                {"total": 0, "pending": 0, "accepted": 0, "modified": 0, "rejected": 0},
            )
            bucket["total"] += 1

            if rec_status == RecommendationStatus.PENDING.value:
                pending += 1
                bucket["pending"] += 1
            elif rec_status == RecommendationStatus.ACCEPTED.value:
                accepted += 1
                bucket["accepted"] += 1
            elif rec_status == RecommendationStatus.MODIFIED.value:
                modified += 1
                bucket["modified"] += 1
            elif rec_status == RecommendationStatus.REJECTED.value:
                rejected += 1
                bucket["rejected"] += 1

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

        by_provider = [
            ProviderTelemetrySummary(provider=p_name, **counts)
            for p_name, counts in sorted(provider_buckets.items())
        ]

        return AITelemetryResponse(
            total_recommendations=total,
            pending_count=pending,
            accepted_count=accepted,
            modified_count=modified,
            rejected_count=rejected,
            decided_count=decided,
            acceptance_rate=acceptance_rate,
            modification_rate=modification_rate,
            rejection_rate=rejection_rate,
            override_rate=override_rate,
            by_provider=by_provider,
        )
