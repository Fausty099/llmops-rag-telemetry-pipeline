"""Unit tests for the LiteLLM source adapter and its contract hand-off."""

import pytest
from pydantic import ValidationError

from src.adapters.base import SourceAdapter
from src.adapters.litellm import LiteLLMAdapter
from src.contracts import RAGTelemetryEvent


def _litellm_payload() -> dict:
    return {
        "id": "chatcmpl-abc123",
        "model": "gpt-4o",
        "messages": [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "What is the refund window?"},
        ],
        "response": {
            "choices": [{"message": {"role": "assistant", "content": "30 days pro-rated."}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        },
        "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
        "startTime": 1764668400.0,
        "endTime": 1764668401.25,
        "metadata": {"user_id": "usr_42", "request_id": "req_meta_1"},
    }


def test_litellm_adapter_implements_source_interface() -> None:
    assert isinstance(LiteLLMAdapter(), SourceAdapter)
    assert LiteLLMAdapter.name == "litellm"


def test_valid_payload_normalizes_to_contract_event() -> None:
    event = RAGTelemetryEvent.model_validate(LiteLLMAdapter().normalize(_litellm_payload()))

    assert event.request_id == "chatcmpl-abc123"
    assert event.user_id == "usr_42"
    assert event.model == "gpt-4o"
    assert event.prompt == "What is the refund window?"
    assert event.response == "30 days pro-rated."
    assert event.usage.prompt_tokens == 120
    assert event.usage.completion_tokens == 40
    assert event.usage.latency_ms == pytest.approx(1250.0)
    assert event.timestamp.tzinfo is not None
    assert event.feedback is None


def test_missing_rag_metadata_falls_back_to_neutral_defaults() -> None:
    normalized = LiteLLMAdapter().normalize(_litellm_payload())

    assert normalized["retrieval"] == {
        "top_k": 1,
        "chunks_retrieved": 0,
        "avg_similarity_score": 0.0,
    }
    RAGTelemetryEvent.model_validate(normalized)


def test_retrieval_metadata_is_mapped_when_present() -> None:
    payload = _litellm_payload()
    payload["metadata"]["retrieval"] = {
        "top_k": 5,
        "chunks_retrieved": 3,
        "avg_similarity_score": 0.82,
    }

    event = RAGTelemetryEvent.model_validate(LiteLLMAdapter().normalize(payload))

    assert event.retrieval.top_k == 5
    assert event.retrieval.chunks_retrieved == 3
    assert event.retrieval.avg_similarity_score == 0.82


def test_feedback_is_mapped_only_for_known_values() -> None:
    payload = _litellm_payload()
    payload["metadata"]["feedback"] = "thumbs_up"
    assert LiteLLMAdapter().normalize(payload)["feedback"] == "thumbs_up"

    payload["metadata"]["feedback"] = "five_stars"
    assert LiteLLMAdapter().normalize(payload)["feedback"] is None


def test_payload_without_usage_is_rejected() -> None:
    payload = _litellm_payload()
    del payload["usage"]
    del payload["response"]["usage"]

    with pytest.raises(TypeError, match="usage"):
        LiteLLMAdapter().normalize(payload)


def test_payload_without_latency_is_rejected() -> None:
    payload = _litellm_payload()
    payload["timestamp"] = "2026-12-02T10:00:00Z"
    del payload["startTime"]
    del payload["endTime"]

    with pytest.raises(ValueError, match="latency"):
        LiteLLMAdapter().normalize(payload)


def test_payload_without_request_id_is_rejected() -> None:
    payload = _litellm_payload()
    del payload["id"]
    del payload["metadata"]["request_id"]

    with pytest.raises(ValueError, match="request identifier"):
        LiteLLMAdapter().normalize(payload)


def test_payload_without_model_is_rejected() -> None:
    payload = _litellm_payload()
    del payload["model"]

    with pytest.raises(ValueError, match="model"):
        LiteLLMAdapter().normalize(payload)


def test_non_dict_payload_is_rejected() -> None:
    with pytest.raises(TypeError):
        LiteLLMAdapter().normalize(["not", "a", "dict"])  # type: ignore[arg-type]


def test_default_retrieval_still_enforces_contract_bounds() -> None:
    payload = _litellm_payload()
    payload["retrieval"] = {"top_k": 0, "chunks_retrieved": 1, "avg_similarity_score": 1.4}

    with pytest.raises(ValidationError):
        RAGTelemetryEvent.model_validate(LiteLLMAdapter().normalize(payload))
