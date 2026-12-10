"""Unit and ingestion tests for LiteLLM proxy telemetry."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from src.adapters import normalize_event
from src.adapters.base import AdapterError
from src.adapters.litellm import LiteLLMAdapter
from src.bronze import run_bronze
from src.contracts import RAGTelemetryEvent
from src.silver import run_silver


@pytest.fixture
def litellm_log() -> dict:
    start = datetime(2026, 12, 1, 8, tzinfo=timezone.utc).timestamp()
    return {
        "id": "chatcmpl-123",
        "call_type": "acompletion",
        "model": "gpt-4o",
        "end_user": "customer-1",
        "startTime": start,
        "endTime": start + 1.25,
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "messages": [
            {"role": "system", "content": "Use the refund policy."},
            {"role": "user", "content": "Send the policy to customer@example.com."},
        ],
        "response": {"choices": [{"message": {"role": "assistant", "content": "Sent."}}]},
    }


def test_normalizes_litellm_chat_log(litellm_log: dict) -> None:
    normalized = LiteLLMAdapter().normalize(litellm_log)
    event = RAGTelemetryEvent.model_validate(normalized)

    assert event.model_dump() == {
        "request_id": "chatcmpl-123",
        "timestamp": datetime(2026, 12, 1, 8, tzinfo=timezone.utc),
        "user_id": "customer-1",
        "model": "gpt-4o",
        "prompt": "Use the refund policy.\nSend the policy to customer@example.com.",
        "response": "Sent.",
        "retrieval": {"top_k": 1, "chunks_retrieved": 0, "avg_similarity_score": 0.0},
        "usage": {"prompt_tokens": 100, "completion_tokens": 50, "latency_ms": 1250.0},
        "feedback": None,
    }


def test_normalizes_iso_timestamps_and_keeps_rag_metadata(litellm_log: dict) -> None:
    litellm_log.update(
        request_id=litellm_log.pop("id"),
        startTime="2026-12-01T10:00:00+02:00",
        endTime="2026-12-01T08:00:00.250Z",
        end_user=None,
        metadata={"user_api_key_user_id": "proxy-user-1"},
        retrieval={"top_k": 3, "chunks_retrieved": 2, "avg_similarity_score": 0.85},
        feedback="thumbs_up",
    )

    event = RAGTelemetryEvent.model_validate(normalize_event(litellm_log))

    assert event.request_id == "chatcmpl-123"
    assert event.timestamp == datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    assert event.usage.latency_ms == 250.0
    assert event.user_id == "proxy-user-1"
    assert event.retrieval.model_dump() == litellm_log["retrieval"]
    assert event.feedback == "thumbs_up"


def test_defaults_when_identity_and_text_are_unlogged(litellm_log: dict) -> None:
    litellm_log.pop("messages")
    litellm_log.update(end_user=None, response=None)

    event = RAGTelemetryEvent.model_validate(normalize_event(litellm_log))

    assert event.user_id == "anonymous"
    assert event.prompt == event.response == ""


@pytest.mark.parametrize(
    ("field", "value", "error_field"),
    [
        ("startTime", "yesterday", "startTime"),
        ("endTime", None, "endTime"),
        ("metadata", [], "metadata"),
        ("messages", 5, "messages"),
        ("response", {"choices": [42]}, r"response\.choices"),
    ],
)
def test_rejects_malformed_proxy_fields(
    litellm_log: dict, field: str, value: object, error_field: str
) -> None:
    litellm_log[field] = value

    with pytest.raises(AdapterError, match=error_field):
        LiteLLMAdapter().normalize(litellm_log)


def test_source_marker_routes_incomplete_proxy_log() -> None:
    with pytest.raises(AdapterError, match="startTime"):
        normalize_event({"source": "litellm"})


def test_silver_ingests_mixed_sources_and_quarantines_failures(
    tmp_path: Path, litellm_log: dict
) -> None:
    raw = tmp_path / "raw.jsonl"
    bronze = tmp_path / "bronze.jsonl"
    quarantine = tmp_path / "quarantine.jsonl"
    silver = tmp_path / "silver.parquet"
    canonical = {
        "request_id": "canonical-1",
        "timestamp": "2026-12-01T08:00:00Z",
        "user_id": "user-1",
        "model": "gpt-4o",
        "prompt": "Where is the policy?",
        "response": "In the handbook.",
        "retrieval": {"top_k": 3, "chunks_retrieved": 1, "avg_similarity_score": 0.85},
        "usage": {"prompt_tokens": 100, "completion_tokens": 50, "latency_ms": 400},
        "source": "litellm",
    }
    malformed = {**litellm_log, "endTime": "invalid"}
    contract_violation = {**litellm_log, "prompt_tokens": -1}
    records = [canonical, litellm_log, litellm_log, malformed, contract_violation]
    lines = [json.dumps(record) for record in records]
    raw.write_text("\n".join(lines) + "\n", encoding="utf-8")

    run_bronze(raw_path=raw, bronze_path=bronze, batch_id="test-batch")
    stats = run_silver(bronze_path=bronze, quarantine_path=quarantine, silver_path=silver)

    assert stats == {
        "bronze_read": 5,
        "silver_written": 2,
        "duplicates_dropped": 1,
        "quarantined": 2,
        "pii_records_redacted": 1,
    }
    events = pd.read_parquet(silver).set_index("request_id")
    assert events.loc["canonical-1", "prompt_redacted"] == canonical["prompt"]
    proxy = events.loc["chatcmpl-123"]
    assert "[REDACTED_EMAIL]" in proxy["prompt_redacted"]
    assert "customer@example.com" not in proxy["prompt_redacted"]
    assert proxy["latency_ms"] == 1250.0
    assert proxy["estimated_cost_usd"] == pytest.approx(0.00075)

    failures = [json.loads(line) for line in quarantine.read_text(encoding="utf-8").splitlines()]
    assert failures[0] == {
        "_batch_id": "test-batch",
        "_line_number": 4,
        "error_type": "adapter_error",
        "error_detail": "LiteLLM endTime must be a valid timestamp",
        "raw_payload": lines[3],
    }
    assert failures[1]["error_type"] == "contract_violation"
    assert failures[1]["error_detail"][0]["loc"] == ["usage", "prompt_tokens"]
    assert failures[1]["raw_payload"] == lines[4]
