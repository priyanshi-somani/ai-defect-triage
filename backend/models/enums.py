"""Domain model enumerations."""

from enum import Enum


class UserRole(str, Enum):
    """User roles defining system authorization boundaries."""
    REPORTER = "ROLE_REPORTER"
    DEVELOPER = "ROLE_DEVELOPER"
    QA_TRIAGE = "ROLE_QA_TRIAGE"
    ADMIN = "ROLE_ADMIN"


class DefectStatus(str, Enum):
    """Defect lifecycle workflow statuses."""
    OPEN = "Open"
    TRIAGED = "Triaged"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    FIXED = "Fixed"
    RETEST = "Retest"
    CLOSED = "Closed"
    REOPENED = "Reopened"


class DefectSeverity(str, Enum):
    """Defect technical and impact severity levels."""
    BLOCKER = "Blocker"
    CRITICAL = "Critical"
    MAJOR = "Major"
    MINOR = "Minor"
    TRIVIAL = "Trivial"


class DefectPriority(str, Enum):
    """Defect scheduling and resolution priority levels."""
    P1 = "P1-Immediate"
    P2 = "P2-High"
    P3 = "P3-Medium"
    P4 = "P4-Low"


class AuditActionType(str, Enum):
    """Audit history mutation action types."""
    CREATED = "CREATED"
    UPDATED = "UPDATED"
    STATUS_CHANGED = "STATUS_CHANGED"
    ASSIGNED = "ASSIGNED"
    REOPENED = "REOPENED"
    # Version 2 AI & duplicate audit actions
    DUPLICATE_CONFIRMED = "DUPLICATE_CONFIRMED"
    DUPLICATE_DISMISSED = "DUPLICATE_DISMISSED"
    AI_RECOMMENDATION_ACCEPTED = "AI_RECOMMENDATION_ACCEPTED"
    AI_RECOMMENDATION_MODIFIED = "AI_RECOMMENDATION_MODIFIED"
    AI_RECOMMENDATION_REJECTED = "AI_RECOMMENDATION_REJECTED"


class RecommendationStatus(str, Enum):
    """Lifecycle status of an advisory V2 AI recommendation."""
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    MODIFIED = "MODIFIED"
    REJECTED = "REJECTED"


class RecommendationDecision(str, Enum):
    """Human oversight decision options for an AI recommendation."""
    ACCEPT = "ACCEPT"
    MODIFY = "MODIFY"
    REJECT = "REJECT"


class DuplicateStatus(str, Enum):
    """Human confirmation status for a detected duplicate defect candidate."""
    CANDIDATE = "CANDIDATE"
    CONFIRMED_DUPLICATE = "CONFIRMED_DUPLICATE"
    DISMISSED = "DISMISSED"
