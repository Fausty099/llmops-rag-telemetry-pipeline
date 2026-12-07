"""Unit tests for Pydantic v2 RAG telemetry data contracts."""

import pytest
from pydantic import ValidationError

from src.contracts import RAGTelemetryEvent


def _valid_payload() -> dict:
    return {
        "request_id": "req_abc123",
        "timestamp": "2026-12-01T10:00:00+02:00",
        "user_id": "usr_1001",
        "model": "gpt-4o",
        "prompt": "What is the refund policy?",
        "response": "30-day pro-rated refund.",
        "retrieval": {
            "top_k": 5,
            "chunks_retrieved": 4,
            "avg_similarity_score": 0.85,
        },
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 50,
            "latency_ms": 420.5,
        },
        "feedback": "thumbs_up",
    }


def test_valid_event_normalizes_timestamp_to_utc() -> None:
    event = RAGTelemetryEvent.model_validate(_valid_payload())
    assert event.timestamp.tzinfo is not None
    assert event.timestamp.hour == 8  # 10:00+02:00 -> 08:00 UTC


def test_similarity_above_one_fails_contract() -> None:
    payload = _valid_payload()
    payload["retrieval"]["avg_similarity_score"] = 1.25
    with pytest.raises(ValidationError):
        RAGTelemetryEvent.model_validate(payload)


def test_negative_latency_fails_contract() -> None:
    payload = _valid_payload()
    payload["usage"]["latency_ms"] = -10.0
    with pytest.raises(ValidationError):
        RAGTelemetryEvent.model_validate(payload)