"""Regex-based PII redaction with audit tracking for LLM prompts and responses."""

from __future__ import annotations

import re

# Order matters: match specific secrets/cards before generic phone numbers
PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("api_key", re.compile(r"\bsk-[a-zA-Z0-9_-]{12,}\b"), "[REDACTED_API_KEY]"),
    ("credit_card", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"), "[REDACTED_CARD]"),
    (
        "email",
        re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(r"(?<!\w)\+?\d{1,3}[-.\s]?\(?\d{2,3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
]


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Replace PII with placeholders and return (redacted_text, detected_pii_types)."""
    redacted = text
    detected: list[str] = []

    for pii_type, pattern, placeholder in PII_PATTERNS:
        if pattern.search(redacted):
            detected.append(pii_type)
            redacted = pattern.sub(placeholder, redacted)

    return redacted, detected