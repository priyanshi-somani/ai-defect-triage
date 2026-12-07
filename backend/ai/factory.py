"""Explicit AIProvider factory driven by configuration settings."""

from typing import Optional
from backend.ai.base import AIProvider
from backend.ai.exceptions import (
    AIProviderConfigurationError,
    AIProviderDisabledError,
)
from backend.ai.gemini_provider import GeminiAIProvider
from backend.ai.mock_provider import MockAIProvider
from backend.config import Settings, settings


def get_ai_provider(config: Optional[Settings] = None) -> AIProvider:
    """Instantiate and return the configured AIProvider without silent fallback.

    Raises:
        AIProviderDisabledError: When AI_ENABLED is False.
        AIProviderConfigurationError: When AI_PROVIDER is unsupported or Gemini config is invalid.
    """
    cfg = config if config is not None else settings
    if not cfg.AI_ENABLED:
        raise AIProviderDisabledError("AI features are disabled (AI_ENABLED=false).")

    provider_name = (cfg.AI_PROVIDER or "").strip().lower()
    if provider_name == "mock":
        return MockAIProvider()
    if provider_name == "gemini":
        return GeminiAIProvider(
            api_key=cfg.GEMINI_API_KEY,
            model=cfg.GEMINI_MODEL,
            timeout_seconds=cfg.AI_TIMEOUT_SECONDS,
        )

    raise AIProviderConfigurationError(
        f"Unsupported AI_PROVIDER '{cfg.AI_PROVIDER}'. Supported values: 'mock', 'gemini'."
    )
