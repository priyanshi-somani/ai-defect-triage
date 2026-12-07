"""DuplicateCandidate SQLAlchemy ORM entity (Version 2 additive table)."""

from datetime import datetime, timezone
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from backend.database import Base
from backend.models.enums import DuplicateStatus


class DuplicateCandidate(Base):
    """Ranked duplicate defect candidate awaiting optional QA/Admin confirmation."""

    __tablename__ = "duplicate_candidates"
    __table_args__ = (
        CheckConstraint(
            "source_defect_id != candidate_defect_id",
            name="ck_duplicate_candidate_distinct_defects",
        ),
        CheckConstraint(
            "similarity_score >= 0.0 AND similarity_score <= 1.0",
            name="ck_duplicate_candidate_score_range",
        ),
        UniqueConstraint(
            "source_defect_id",
            "candidate_defect_id",
            name="uq_duplicate_candidate_pair",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    source_defect_id = Column(
        String(20),
        ForeignKey("defects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_defect_id = Column(
        String(20),
        ForeignKey("defects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    similarity_score = Column(Float, nullable=False)
    explanation = Column(JSON, nullable=True)
    confirmed_status = Column(
        String(30),
        nullable=False,
        default=DuplicateStatus.CANDIDATE.value,
        index=True,
    )
    confirmed_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    confirmation_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    confirmed_at = Column(DateTime, nullable=True)

    source_defect = relationship("Defect", foreign_keys=[source_defect_id])
    candidate_defect = relationship("Defect", foreign_keys=[candidate_defect_id])
    confirmer = relationship("User", foreign_keys=[confirmed_by])

    def __repr__(self) -> str:
        return (
            f"<DuplicateCandidate id={self.id} source='{self.source_defect_id}' "
            f"candidate='{self.candidate_defect_id}' score={self.similarity_score:.3f} "
            f"status='{self.confirmed_status}'>"
        )
