"""End-to-end CLI orchestrator for the LLMOps & RAG Telemetry Pipeline."""

from __future__ import annotations

import json

from src.bronze import run_bronze
from src.generate_logs import generate_logs
from src.gold import run_gold
from src.silver import run_silver


def run_pipeline(regenerate_raw: bool = True) -> dict:
    """Execute Generate -> Bronze -> Silver -> Gold in sequence."""
    report: dict = {}

    if regenerate_raw:
        report["raw_generation"] = generate_logs()

    report["bronze"] = run_bronze()
    report["silver"] = run_silver()
    report["gold"] = run_gold()
    return report


if __name__ == "__main__":
    summary = run_pipeline(regenerate_raw=True)
    print(json.dumps(summary, indent=2))