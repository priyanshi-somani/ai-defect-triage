"""Deterministic offline MockAIProvider for reproducible automated testing."""

from typing import List, Tuple
from backend.ai.base import AIProvider
from backend.models.enums import DefectPriority, DefectSeverity
from backend.schemas.ai import AITriageInput, AIProviderTriageOutput


class MockAIProvider(AIProvider):
    """Offline, zero-dependency, deterministic AIProvider for automated tests and demos."""

    MODEL_ID = "deterministic-mock-v1"

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_name(self) -> str:
        return self.MODEL_ID

    def analyze_triage(self, payload: AITriageInput) -> AIProviderTriageOutput:
        """Deterministically classify severity, priority, module, tags, and summary."""
        combined_text = (
            f"{payload.title} {payload.description} "
            f"{payload.actual_result} {payload.environment}"
        ).lower()

        severity, priority, confidence = self._classify_impact(combined_text)
        tags = self._extract_tags(combined_text, payload.module)
        summary = self._build_summary(payload, severity, priority)
        rationale = (
            f"Deterministic offline classification for module '{payload.module}' "
            f"yielding {severity.value} / {priority.value}."
        )

        return AIProviderTriageOutput(
            severity=severity,
            priority=priority,
            module=payload.module.strip(),
            summary=summary,
            tags=tags,
            confidence=confidence,
            rationale=rationale,
        )

    @staticmethod
    def _classify_impact(text: str) -> Tuple[DefectSeverity, DefectPriority, float]:
        if any(k in text for k in ("data loss", "outage", "blocker", "unusable", "security breach")):
            return DefectSeverity.BLOCKER, DefectPriority.P1, 0.92
        if any(k in text for k in ("crash", "500", "504", "timeout", "payment", "unauthorized")):
            return DefectSeverity.CRITICAL, DefectPriority.P1, 0.88
        if any(k in text for k in ("error", "fail", "exception", "broken", "422", "409")):
            return DefectSeverity.MAJOR, DefectPriority.P2, 0.82
        if any(k in text for k in ("typo", "cosmetic", "alignment", "spacing", "tooltip")):
            return DefectSeverity.TRIVIAL, DefectPriority.P4, 0.78
        return DefectSeverity.MINOR, DefectPriority.P3, 0.75

    @staticmethod
    def _extract_tags(text: str, module: str) -> List[str]:
        tags: List[str] = []
        module_tag = module.strip().lower().replace(" ", "-")[:50]
        if module_tag:
            tags.append(module_tag)

        keyword_tags = (
            ("timeout", "timeout"),
            ("500", "http-5xx"),
            ("504", "http-5xx"),
            ("auth", "authentication"),
            ("login", "authentication"),
            ("payment", "payments"),
            ("sql", "database"),
            ("ui", "ui"),
            ("regression", "regression"),
        )
        for needle, tag in keyword_tags:
            if needle in text and tag not in tags:
                tags.append(tag)
            if len(tags) >= 5:
                break

        return tags

    @staticmethod
    def _build_summary(
        payload: AITriageInput,
        severity: DefectSeverity,
        priority: DefectPriority,
    ) -> str:
        raw_summary = (
            f"Advisory triage for {payload.defect_id} ({payload.module}): "
            f"{payload.title.strip()} [Suggested {severity.value}, {priority.value}]"
        )
        return raw_summary[:500]
