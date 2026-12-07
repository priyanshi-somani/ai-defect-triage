"""Optional GeminiAIProvider implemented over httpx using env-only configuration."""

import json
import logging
from typing import Optional
import httpx
from pydantic import ValidationError

from backend.ai.base import AIProvider
from backend.ai.exceptions import (
    AIProviderConfigurationError,
    AIProviderError,
    AIProviderResponseError,
    AIProviderTimeoutError,
)
from backend.models.enums import DefectPriority, DefectSeverity
from backend.schemas.ai import AITriageInput, AIProviderTriageOutput

logger = logging.getLogger("ai.gemini_provider")

GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiAIProvider(AIProvider):
    """Optional live Gemini HTTP adapter configured strictly from environment settings."""

    def __init__(
        self,
        api_key: Optional[str],
        model: Optional[str],
        timeout_seconds: float = 5.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        cleaned_key = (api_key or "").strip()
        cleaned_model = (model or "").strip()
        if not cleaned_key:
            raise AIProviderConfigurationError(
                "GEMINI_API_KEY is required when AI_PROVIDER='gemini'."
            )
        if not cleaned_model:
            raise AIProviderConfigurationError(
                "GEMINI_MODEL must be configured when AI_PROVIDER='gemini'."
            )
        if timeout_seconds <= 0:
            raise AIProviderConfigurationError("AI_TIMEOUT_SECONDS must be positive.")

        self._api_key = cleaned_key
        self._model = cleaned_model
        self._timeout_seconds = float(timeout_seconds)
        self._http_client = http_client

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model

    def analyze_triage(self, payload: AITriageInput) -> AIProviderTriageOutput:
        """Call Gemini generateContent endpoint and strictly validate JSON triage output."""
        endpoint = f"{GEMINI_API_BASE_URL}/{self._model}:generateContent"
        request_body = {
            "contents": [
                {
                    "parts": [
                        {"text": self._build_prompt(payload)},
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    endpoint,
                    json=request_body,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(endpoint, json=request_body, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning("GeminiAIProvider request timed out after %.2fs", self._timeout_seconds)
            raise AIProviderTimeoutError(
                f"Gemini request timed out after {self._timeout_seconds}s."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("GeminiAIProvider HTTP transport failure: %s", type(exc).__name__)
            raise AIProviderError("Gemini HTTP request failed.") from exc

        if response.status_code >= 400:
            logger.warning("GeminiAIProvider returned HTTP status %d", response.status_code)
            raise AIProviderResponseError(
                f"Gemini provider returned HTTP {response.status_code}."
            )

        return self._parse_response(response)

    @staticmethod
    def _build_prompt(payload: AITriageInput) -> str:
        severities = ", ".join(item.value for item in DefectSeverity)
        priorities = ", ".join(item.value for item in DefectPriority)
        return (
            "You are an advisory software defect triage assistant. "
            "Return ONLY a JSON object with keys: "
            "severity, priority, module, summary, tags, confidence, rationale. "
            f"Valid severity values: [{severities}]. "
            f"Valid priority values: [{priorities}]. "
            "confidence must be a float between 0.0 and 1.0. "
            f"Defect ID: {payload.defect_id}\n"
            f"Title: {payload.title}\n"
            f"Module: {payload.module}\n"
            f"Environment: {payload.environment}\n"
            f"Description: {payload.description}\n"
            f"Steps: {payload.steps_to_reproduce}\n"
            f"Expected: {payload.expected_result}\n"
            f"Actual: {payload.actual_result}"
        )

    @staticmethod
    def _parse_response(response: httpx.Response) -> AIProviderTriageOutput:
        try:
            body = response.json()
            candidates = body["candidates"]
            raw_text = candidates[0]["content"]["parts"][0]["text"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AIProviderResponseError(
                "Gemini response missing expected candidate JSON text."
            ) from exc

        if not isinstance(raw_text, str) or not raw_text.strip():
            raise AIProviderResponseError("Gemini candidate text payload is empty.")

        cleaned_text = raw_text.strip()
        if cleaned_text.startswith("```"):
            lines = cleaned_text.splitlines()
            if len(lines) >= 3 and lines[-1].strip() == "```":
                cleaned_text = "\n".join(lines[1:-1]).strip()

        try:
            parsed = json.loads(cleaned_text)
        except ValueError as exc:
            raise AIProviderResponseError("Gemini candidate output is not valid JSON.") from exc

        try:
            return AIProviderTriageOutput.model_validate(parsed)
        except ValidationError as exc:
            raise AIProviderResponseError(
                f"Gemini output violated AIProviderTriageOutput schema: {exc}"
            ) from exc
