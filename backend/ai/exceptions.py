"""Typed exceptions for Version 2 AI provider abstraction."""


class AIProviderError(Exception):
    """Base exception raised for AI provider failures."""


class AIProviderDisabledError(AIProviderError):
    """Raised when an AI provider is requested while AI_ENABLED is false."""


class AIProviderConfigurationError(AIProviderError):
    """Raised when AI provider configuration is missing, invalid, or unsupported."""


class AIProviderTimeoutError(AIProviderError):
    """Raised when an AI provider request exceeds AI_TIMEOUT_SECONDS."""


class AIProviderResponseError(AIProviderError):
    """Raised when an AI provider returns an HTTP error, malformed payload, or invalid schema."""
