"""Abstract AIProvider interface for Version 2 advisory triage."""

from abc import ABC, abstractmethod
from backend.schemas.ai import AITriageInput, AIProviderTriageOutput


class AIProvider(ABC):
    """Abstract provider boundary decoupling triage workflows from specific AI backends."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Return canonical provider identifier (e.g., 'mock', 'gemini')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Return active model identifier used by this provider."""

    @abstractmethod
    def analyze_triage(self, payload: AITriageInput) -> AIProviderTriageOutput:
        """Generate a schema-validated advisory triage output for a sanitized defect payload."""
