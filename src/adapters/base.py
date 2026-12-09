"""Base interface for proxy-log adapters that feed the Silver contract."""

from __future__ import annotations

from abc import ABC, abstractmethod


class SourceAdapter(ABC):
    """Normalize a vendor-specific log payload into RAGTelemetryEvent fields."""

    name: str

    @abstractmethod
    def normalize(self, raw_event: dict) -> dict:
        """Map a raw proxy record to a dict accepted by RAGTelemetryEvent."""
