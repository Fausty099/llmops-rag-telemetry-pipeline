"""Pydantic v2 data contracts for incoming RAG telemetry events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RetrievalMetrics(BaseModel):
    top_k: int = Field(ge=1)
    chunks_retrieved: int = Field(ge=0)
    avg_similarity_score: float = Field(ge=0.0, le=1.0)


class UsageMetrics(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    latency_ms: float = Field(gt=0.0)


class RAGTelemetryEvent(BaseModel):
    request_id: str = Field(min_length=1)
    timestamp: datetime
    user_id: str = Field(min_length=1)
    model: str = Field(min_length=1)
    prompt: str
    response: str
    retrieval: RetrievalMetrics
    usage: UsageMetrics
    feedback: Literal["thumbs_up", "thumbs_down"] | None = None

    @field_validator("timestamp")
    @classmethod
    def ensure_utc(cls, value: datetime) -> datetime:
        """Normalize all timestamps to timezone-aware UTC."""
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)