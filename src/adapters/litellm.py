"""Adapter that maps standard LiteLLM proxy logs onto the canonical contract.

LiteLLM emits OpenAI-style payloads: chat `messages`, a nested `response` with
`choices`/`usage`, epoch `startTime`/`endTime` timestamps and request metadata
under `metadata`. RAG metadata is not part of a proxy log, so retrieval fields
fall back to neutral defaults that still satisfy the Silver contract.
"""

from __future__ import annotations

from datetime import datetime, timezone

from src.adapters.base import SourceAdapter

DEFAULT_RETRIEVAL = {"top_k": 1, "chunks_retrieved": 0, "avg_similarity_score": 0.0}
VALID_FEEDBACK = ("thumbs_up", "thumbs_down")


def _message_text(message: object) -> str:
    """Extract plain text from an OpenAI-style message (string or content parts)."""
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        ).strip()
    return ""


def _metadata(raw_event: dict) -> dict:
    metadata = raw_event.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


def _extract_request_id(raw_event: dict) -> str:
    candidates = [
        raw_event.get("request_id"),
        raw_event.get("id"),
        raw_event.get("litellm_call_id"),
        _metadata(raw_event).get("request_id"),
    ]
    for candidate in candidates:
        if isinstance(candidate, str) and candidate:
            return candidate
    raise ValueError("LiteLLM payload is missing a request identifier")


def _extract_timestamp(raw_event: dict) -> datetime | str:
    timestamp = raw_event.get("timestamp")
    if isinstance(timestamp, str) and timestamp:
        return timestamp
    if isinstance(timestamp, (int, float)):
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    start_time = raw_event.get("startTime")
    if isinstance(start_time, (int, float)):
        return datetime.fromtimestamp(start_time, tz=timezone.utc)
    raise ValueError("LiteLLM payload is missing a timestamp (timestamp or startTime)")


def _extract_user_id(raw_event: dict) -> str:
    metadata = _metadata(raw_event)
    for key in ("user_id", "end_user_id", "user_api_key_alias"):
        value = metadata.get(key)
        if isinstance(value, str) and value:
            return value
    for key in ("user_id", "user"):
        value = raw_event.get(key)
        if isinstance(value, str) and value:
            return value
    return "anonymous"


def _extract_prompt(raw_event: dict) -> str:
    prompt = raw_event.get("prompt")
    if isinstance(prompt, str):
        return prompt
    messages = raw_event.get("messages")
    if isinstance(messages, list):
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "user":
                text = _message_text(message)
                if text:
                    return text
    return ""


def _extract_response(raw_event: dict) -> str:
    response = raw_event.get("response")
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        choices = response.get("choices")
        if isinstance(choices, list) and choices:
            return _message_text(choices[0].get("message"))
    return ""


def _extract_retrieval(raw_event: dict) -> dict:
    retrieval = raw_event.get("retrieval")
    if not isinstance(retrieval, dict):
        retrieval = _metadata(raw_event).get("retrieval")
    if not isinstance(retrieval, dict):
        return dict(DEFAULT_RETRIEVAL)
    return {key: retrieval.get(key, default) for key, default in DEFAULT_RETRIEVAL.items()}


def _extract_latency_ms(raw_event: dict) -> float:
    latency_ms = raw_event.get("latency_ms")
    if isinstance(latency_ms, (int, float)) and latency_ms > 0:
        return float(latency_ms)
    start_time = raw_event.get("startTime")
    end_time = raw_event.get("endTime")
    if isinstance(start_time, (int, float)) and isinstance(end_time, (int, float)):
        latency = round((end_time - start_time) * 1000.0, 3)
        if latency > 0:
            return latency
    raise ValueError("LiteLLM payload is missing a positive latency (latency_ms or startTime/endTime)")


def _extract_usage(raw_event: dict) -> dict:
    usage = raw_event.get("usage")
    if not isinstance(usage, dict):
        response = raw_event.get("response")
        usage = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        raise TypeError("LiteLLM payload is missing usage metrics")
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if not isinstance(prompt_tokens, (int, float)) or not isinstance(completion_tokens, (int, float)):
        raise TypeError("LiteLLM usage metrics must include numeric token counts")
    return {
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "latency_ms": _extract_latency_ms(raw_event),
    }


def _extract_feedback(raw_event: dict) -> str | None:
    feedback = raw_event.get("feedback", _metadata(raw_event).get("feedback"))
    return feedback if feedback in VALID_FEEDBACK else None


class LiteLLMAdapter(SourceAdapter):
    """Map standard LiteLLM proxy request logs onto RAGTelemetryEvent fields."""

    name = "litellm"

    def normalize(self, raw_event: dict) -> dict:
        if not isinstance(raw_event, dict):
            raise TypeError("LiteLLMAdapter.normalize expects a dict payload")
        model = raw_event.get("model")
        if not isinstance(model, str) or not model:
            raise ValueError("LiteLLM payload is missing a model name")
        return {
            "request_id": _extract_request_id(raw_event),
            "timestamp": _extract_timestamp(raw_event),
            "user_id": _extract_user_id(raw_event),
            "model": model,
            "prompt": _extract_prompt(raw_event),
            "response": _extract_response(raw_event),
            "retrieval": _extract_retrieval(raw_event),
            "usage": _extract_usage(raw_event),
            "feedback": _extract_feedback(raw_event),
        }
