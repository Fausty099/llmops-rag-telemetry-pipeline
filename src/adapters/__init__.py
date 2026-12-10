"""Dispatch known proxy payloads before canonical validation."""

from src.adapters.base import SourceAdapter
from src.adapters.litellm import LiteLLMAdapter

_LITELLM: SourceAdapter = LiteLLMAdapter()


def normalize_event(raw_event: object) -> object:
    if not isinstance(raw_event, dict):
        return raw_event

    fields = raw_event.keys()
    if {"timestamp", "retrieval", "usage"} <= fields:
        return raw_event

    if raw_event.get("source") == "litellm" or (
        fields & {"startTime", "endTime"} and fields & {"id", "request_id", "call_type"}
    ):
        return _LITELLM.normalize(raw_event)

    return raw_event
