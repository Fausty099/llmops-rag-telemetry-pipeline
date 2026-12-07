"""Unit tests for regex-based PII redaction."""

from src.pii_redactor import redact_pii


def test_redacts_all_pii_types() -> None:
    text = (
        "Contact sarah@acme.io or +233-24-555-0192. "
        "Card 4532-1190-8832-4410, key sk-live-98a7bc65d4e3f210."
    )
    cleaned, detected = redact_pii(text)

    assert "sarah@acme.io" not in cleaned
    assert "+233-24-555-0192" not in cleaned
    assert "4532-1190-8832-4410" not in cleaned
    assert "sk-live-98a7bc65d4e3f210" not in cleaned
    assert set(detected) == {"api_key", "credit_card", "email", "phone"}


def test_clean_text_passes_unchanged() -> None:
    text = "Summarize the Q3 compliance policy for remote contractors."
    cleaned, detected = redact_pii(text)

    assert cleaned == text
    assert detected == []