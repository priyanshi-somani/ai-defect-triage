"""AIRecommendation SQLAlchemy ORM entity (Version 2 additive table)."""

from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship
from backend.database import Base
from backend.models.enums import RecommendationStatus


class AIRecommendation(Base):
    """Advisory AI triage recommendation stored separately from authoritative Defect fields."""

    __tablename__ = "ai_recommendations"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    defect_id = Column(String(20), ForeignKey("defects.id", ondelete="CASCADE"), nullable=False, index=True)
    recommendation_type = Column(String(50), nullable=False, default="TRIAGE")

    recommended_severity = Column(String(20), nullable=False)
    recommended_priority = Column(String(20), nullable=False)
    recommended_module = Column(String(100), nullable=False)
    recommended_summary = Column(Text, nullable=False)
    recommended_tags = Column(JSON, nullable=False, default=list)
    confidence = Column(Float, nullable=False)

    provider = Column(String(50), nullable=False)
    model = Column(String(100), nullable=False)
    status = Column(String(30), nullable=False, default=RecommendationStatus.PENDING.value, index=True)

    decided_severity = Column(String(20), nullable=True)
    decided_priority = Column(String(20), nullable=True)
    decided_module = Column(String(100), nullable=True)
    decision_notes = Column(Text, nullable=True)

    sanitized_payload_meta = Column(JSON, nullable=True)
    raw_response_meta = Column(JSON, nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    decided_at = Column(DateTime, nullable=True)
    decided_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    defect = relationship("Defect", foreign_keys=[defect_id])
    decider = relationship("User", foreign_keys=[decided_by])

    def __repr__(self) -> str:
        return (
            f"<AIRecommendation id={self.id} defect_id='{self.defect_id}' "
            f"status='{self.status}' provider='{self.provider}'>"
        )
