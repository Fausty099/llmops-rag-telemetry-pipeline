"""Normalize LiteLLM's standard proxy logging payload."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from pydantic import TypeAdapter, ValidationError

from src.adapters.base import AdapterError

_TIMESTAMP = TypeAdapter(datetime)


def _parse_timestamp(value: object, field: str) -> datetime:
    try:
        timestamp = _TIMESTAMP.validate_python(value)
    except ValidationError as exc:
        raise AdapterError(f"LiteLLM {field} must be a valid timestamp") from exc
    if timestamp.tzinfo is None:
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp


def _as_text(value: object, field: str) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    raise AdapterError(f"LiteLLM {field} must be a string, object, array, or null")


def _message_text(message: object, field: str) -> str:
    if isinstance(message, dict) and "content" in message:
        return _as_text(message["content"], field)
    return _as_text(message, field)


def _prompt_text(messages: object) -> str:
    if isinstance(messages, list):
        return "\n".join(_message_text(message, "messages") for message in messages)
    return _message_text(messages, "messages")


def _response_text(response: object) -> str:
    if not isinstance(response, dict) or "choices" not in response:
        return _as_text(response, "response")

    choices = response["choices"]
    if not isinstance(choices, list) or not all(isinstance(choice, dict) for choice in choices):
        raise AdapterError("LiteLLM response.choices must be an array of objects")
    return "\n".join(
        _message_text(choice.get("message", choice.get("text", choice)), "response.choices")
        for choice in choices
    )


class LiteLLMAdapter:
    def normalize(self, raw_event: dict) -> dict:
        """Map standard log fields, with defaults for unlogged text and RAG metrics."""
        start = _parse_timestamp(raw_event.get("startTime"), "startTime")
        end = _parse_timestamp(raw_event.get("endTime"), "endTime")

        metadata = raw_event.get("metadata")
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            raise AdapterError("LiteLLM metadata must be an object")
        user_id = raw_event.get("end_user") or metadata.get("user_api_key_user_id") or "anonymous"

        retrieval = raw_event.get("retrieval")
        if retrieval is None:
            retrieval = {"top_k": 1, "chunks_retrieved": 0, "avg_similarity_score": 0.0}

        return {
            "request_id": raw_event.get("id", raw_event.get("request_id")),
            "timestamp": start,
            "user_id": user_id,
            "model": raw_event.get("model"),
            "prompt": _prompt_text(raw_event.get("messages")),
            "response": _response_text(raw_event.get("response")),
            "retrieval": retrieval,
            "usage": {
                "prompt_tokens": raw_event.get("prompt_tokens"),
                "completion_tokens": raw_event.get("completion_tokens"),
                "latency_ms": (end - start).total_seconds() * 1000,
            },
            "feedback": raw_event.get("feedback"),
        }
