"""Interface for mapping proxy telemetry to canonical event fields."""

from typing import Protocol


class AdapterError(ValueError):
    """A source payload could not be normalized."""


class SourceAdapter(Protocol):
    def normalize(self, raw_event: dict) -> dict:
        """Map a source event into fields for RAGTelemetryEvent validation."""
        ...
