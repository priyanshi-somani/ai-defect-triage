"""Strict Pydantic schemas for Version 2 AI provider inputs and outputs."""

import math
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from backend.models.enums import DefectSeverity, DefectPriority


class AITriageInput(BaseModel):
    """Structured defect payload transmitted to an AIProvider for advisory triage."""

    model_config = ConfigDict(extra="forbid")

    defect_id: str = Field(..., min_length=1, max_length=20)
    title: str = Field(..., min_length=1, max_length=255)
    description: str = Field(..., min_length=1, max_length=10000)
    steps_to_reproduce: str = Field(..., min_length=1, max_length=10000)
    expected_result: str = Field(..., min_length=1, max_length=5000)
    actual_result: str = Field(..., min_length=1, max_length=5000)
    environment: str = Field(..., min_length=1, max_length=500)
    module: str = Field(..., min_length=1, max_length=100)


class AIProviderTriageOutput(BaseModel):
    """Strict guardrail schema validating every AIProvider triage response."""

    model_config = ConfigDict(extra="forbid")

    severity: DefectSeverity = Field(..., description="Advisory severity matching DefectSeverity enum")
    priority: DefectPriority = Field(..., description="Advisory priority matching DefectPriority enum")
    module: str = Field(..., description="Suggested impacted system module (1-100 chars)")
    summary: str = Field(..., description="Concise advisory triage summary (10-500 chars)")
    tags: List[str] = Field(default_factory=list, description="Up to 10 concise classification tags")
    confidence: float = Field(..., description="Normalized confidence score in [0.0, 1.0]")
    rationale: Optional[str] = Field(default=None, description="Optional short advisory rationale")

    @field_validator("severity", mode="before")
    @classmethod
    def validate_severity(cls, value):
        if isinstance(value, DefectSeverity):
            return value
        if not isinstance(value, str):
            raise ValueError("severity must be a valid DefectSeverity string.")
        return DefectSeverity(value.strip())

    @field_validator("priority", mode="before")
    @classmethod
    def validate_priority(cls, value):
        if isinstance(value, DefectPriority):
            return value
        if not isinstance(value, str):
            raise ValueError("priority must be a valid DefectPriority string.")
        return DefectPriority(value.strip())

    @field_validator("module", mode="before")
    @classmethod
    def validate_module(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("module must be a string.")
        cleaned = value.strip()
        if not cleaned or len(cleaned) > 100:
            raise ValueError("module must be between 1 and 100 characters.")
        return cleaned

    @field_validator("summary", mode="before")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        if not isinstance(value, str):
            raise ValueError("summary must be a string.")
        cleaned = value.strip()
        if len(cleaned) < 10 or len(cleaned) > 500:
            raise ValueError("summary must be between 10 and 500 characters.")
        return cleaned

    @field_validator("tags", mode="before")
    @classmethod
    def validate_tags(cls, value) -> List[str]:
        if not isinstance(value, list):
            raise ValueError("tags must be a list of strings.")
        if len(value) > 10:
            raise ValueError("tags must contain at most 10 entries.")
        cleaned_tags: List[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("each tag must be a string.")
            tag = item.strip()
            if not tag or len(tag) > 50:
                raise ValueError("each tag must be between 1 and 50 characters.")
            cleaned_tags.append(tag)
        return cleaned_tags

    @field_validator("confidence", mode="before")
    @classmethod
    def validate_confidence(cls, value) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("confidence must be a numeric float between 0.0 and 1.0.")
        score = float(value)
        if not math.isfinite(score) or score < 0.0 or score > 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0.")
        return score

    @field_validator("rationale", mode="before")
    @classmethod
    def validate_rationale(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("rationale must be a string when provided.")
        cleaned = value.strip()
        if len(cleaned) > 1000:
            raise ValueError("rationale must not exceed 1000 characters.")
        return cleaned or None
