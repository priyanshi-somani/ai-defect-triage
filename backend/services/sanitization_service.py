"""Pre-transmission privacy and secret redaction service for Version 2 AI calls.

Addresses Requirements:
- FR-078: Redact API keys, Bearer/Authorization tokens, passwords/secrets,
  embedded URL credentials, private/internal URLs, private IPs, and email PII
  before transmitting defect text to any AIProvider.
- FR-079: Pass only sanitized copy to AIProvider and return redaction category
  counts without persisting unredacted secret values.
- RISK-V2-006: Prevent leakage of sensitive credentials or PII to external LLMs.
"""

import re
from typing import Any, Dict, List, Pattern, Tuple

from backend.schemas.ai import AITriageInput


class SanitizationService:
    """Stateless regex-based sanitization pipeline applied prior to AIProvider calls."""

    # Ordered rules: credentials/tokens/keys execute before URLs/IPs/emails so
    # embedded credentials (e.g., postgresql://user:pass@host) are stripped cleanly.
    _URL_CREDENTIALS_RE: Pattern[str] = re.compile(
        r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^\s/@:]+:[^\s/@]+)@"
    )
    _AUTH_HEADER_BEARER_RE: Pattern[str] = re.compile(
        r"\b(Authorization\s*:\s*Bearer|Bearer)\s+[A-Za-z0-9\-._~+/=]{8,}",
        re.IGNORECASE,
    )
    _AUTH_HEADER_OTHER_RE: Pattern[str] = re.compile(
        r"\b(Authorization\s*:\s*(?:Basic|Token|ApiKey))\s+[A-Za-z0-9\-._~+/=]{6,}",
        re.IGNORECASE,
    )
    _API_KEY_KV_RE: Pattern[str] = re.compile(
        r"\b(x-api-key|api[_-]?key)\s*([:=])\s*(['\"]?)([^\s'\",;)}\]]{6,})\3",
        re.IGNORECASE,
    )
    _API_KEY_PREFIX_RE: Pattern[str] = re.compile(
        r"\b(?:sk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{12,}|"
        r"AIza[0-9A-Za-z\-_]{12,}|"
        r"ghp_[A-Za-z0-9]{16,}|"
        r"gho_[A-Za-z0-9]{16,}|"
        r"xox[baprs]-[A-Za-z0-9\-]{10,}|"
        r"AKIA[0-9A-Z]{16})\b"
    )
    _PASSWORD_KV_RE: Pattern[str] = re.compile(
        r"\b(password|passwd|pwd)\s*([:=])\s*(['\"]?)([^\s'\",;)}\]]+)\3",
        re.IGNORECASE,
    )
    _SECRET_KV_RE: Pattern[str] = re.compile(
        r"\b(secret|secret_key|client_secret|private_key|access_token|refresh_token|auth_token)"
        r"\s*([:=])\s*(['\"]?)([^\s'\",;)}\]]+)\3",
        re.IGNORECASE,
    )
    _INTERNAL_URL_RE: Pattern[str] = re.compile(
        r"\b(?:https?|postgres(?:ql)?|mysql|redis|mongodb)://"
        r"(?:\[REDACTED_SECRET\]@)?"
        r"(?:localhost|127\.0\.0\.1|"
        r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
        r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
        r"192\.168\.\d{1,3}\.\d{1,3}|"
        r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.(?:local|internal|corp|lan|intranet))"
        r"(?::\d{1,5})?(?:/[^\s'\"`<>)]*)?",
        re.IGNORECASE,
    )
    _PRIVATE_IP_RE: Pattern[str] = re.compile(
        r"\b(?:127\.0\.0\.1|"
        r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
        r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
        r"192\.168\.\d{1,3}\.\d{1,3})(?::\d{1,5})?\b"
    )
    _EMAIL_RE: Pattern[str] = re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    )
    _INTERNAL_HOST_RE: Pattern[str] = re.compile(
        r"\b[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.(?:local|internal|corp|lan|intranet)(?::\d{1,5})?\b",
        re.IGNORECASE,
    )

    @classmethod
    def sanitize_text(cls, text: str) -> Tuple[str, Dict[str, int]]:
        """Redact sensitive credentials, internal endpoints, and PII from text."""
        if not text:
            return text, {}

        counts: Dict[str, int] = {}
        sanitized = text

        def _apply(pattern: Pattern[str], repl: Any, category: str) -> None:
            nonlocal sanitized
            sanitized, n = pattern.subn(repl, sanitized)
            if n > 0:
                counts[category] = counts.get(category, 0) + n

        # 1. URL embedded credentials
        _apply(cls._URL_CREDENTIALS_RE, r"\1[REDACTED_SECRET]@", "secret")
        # 2. Bearer / Authorization headers
        _apply(cls._AUTH_HEADER_BEARER_RE, r"\1 [REDACTED_TOKEN]", "token")
        _apply(cls._AUTH_HEADER_OTHER_RE, r"\1 [REDACTED_TOKEN]", "token")
        # 3. API keys (KV + prefixed)
        _apply(cls._API_KEY_KV_RE, r"\1\2\3[REDACTED_API_KEY]\3", "api_key")
        _apply(cls._API_KEY_PREFIX_RE, "[REDACTED_API_KEY]", "api_key")
        # 4. Passwords and generic secret assignments
        _apply(cls._PASSWORD_KV_RE, r"\1\2\3[REDACTED_PASSWORD]\3", "password")
        _apply(cls._SECRET_KV_RE, r"\1\2\3[REDACTED_SECRET]\3", "secret")
        # 5. Internal / localhost / private-IP URLs
        _apply(cls._INTERNAL_URL_RE, "[REDACTED_INTERNAL_URL]", "internal_url")
        # 6. Bare private IPv4 addresses
        _apply(cls._PRIVATE_IP_RE, "[REDACTED_PRIVATE_IP]", "private_ip")
        # 7. Email PII (runs before bare internal hostnames so user@corp.local -> [REDACTED_EMAIL])
        _apply(cls._EMAIL_RE, "[REDACTED_EMAIL]", "email")
        # 8. Bare internal hostnames (*.local, *.internal, *.corp, *.lan, *.intranet)
        _apply(cls._INTERNAL_HOST_RE, "[REDACTED_INTERNAL_URL]", "internal_url")

        return sanitized, counts

    @classmethod
    def sanitize_triage_input(
        cls, payload: AITriageInput
    ) -> Tuple[AITriageInput, Dict[str, Any]]:
        """Return a sanitized AITriageInput copy and redaction count metadata only."""
        fields_to_sanitize = (
            "title",
            "description",
            "steps_to_reproduce",
            "expected_result",
            "actual_result",
            "environment",
            "module",
        )

        sanitized_fields: Dict[str, str] = {}
        aggregate_counts: Dict[str, int] = {}
        fields_redacted: List[str] = []

        for field_name in fields_to_sanitize:
            original_value = getattr(payload, field_name)
            cleaned_value, field_counts = cls.sanitize_text(original_value)
            sanitized_fields[field_name] = cleaned_value
            if field_counts:
                fields_redacted.append(field_name)
                for cat, cnt in field_counts.items():
                    aggregate_counts[cat] = aggregate_counts.get(cat, 0) + cnt

        sanitized_payload = AITriageInput(
            defect_id=payload.defect_id,
            **sanitized_fields,
        )
        metadata: Dict[str, Any] = {
            "sanitized": True,
            "total_redactions": sum(aggregate_counts.values()),
            "redacted_counts": aggregate_counts,
            "fields_redacted": fields_redacted,
        }
        return sanitized_payload, metadata
