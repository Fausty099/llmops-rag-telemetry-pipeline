"""Silver layer: validate contracts, quarantine errors, deduplicate, redact PII, and write Parquet."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from src.adapters import normalize_event
from src.adapters.base import AdapterError
from src.contracts import RAGTelemetryEvent
from src.pii_redactor import redact_pii

BRONZE_PATH = Path("data/bronze/rag_telemetry_bronze.jsonl")
QUARANTINE_PATH = Path("data/quarantine/rag_telemetry_quarantine.jsonl")
SILVER_PATH = Path("data/silver/rag_telemetry_silver.parquet")
PRICING_PATH = Path("config/model_pricing.json")


def _load_pricing(pricing_path: Path) -> dict[str, dict[str, float]]:
    return json.loads(pricing_path.read_text(encoding="utf-8"))


def _compute_cost(model: str, prompt_tokens: int, completion_tokens: int, pricing: dict) -> float:
    rates = pricing.get(model, {"input_per_1k_usd": 0.0, "output_per_1k_usd": 0.0})
    input_cost = (prompt_tokens / 1000.0) * rates["input_per_1k_usd"]
    output_cost = (completion_tokens / 1000.0) * rates["output_per_1k_usd"]
    return round(input_cost + output_cost, 6)


def run_silver(
    bronze_path: Path = BRONZE_PATH,
    quarantine_path: Path = QUARANTINE_PATH,
    silver_path: Path = SILVER_PATH,
    pricing_path: Path = PRICING_PATH,
) -> dict[str, int]:
    """Transform Bronze JSONL into validated, PII-redacted Silver Parquet + Quarantine DLQ."""
    pricing = _load_pricing(pricing_path)
    quarantine_path.parent.mkdir(parents=True, exist_ok=True)
    silver_path.parent.mkdir(parents=True, exist_ok=True)

    seen_request_ids: set[str] = set()
    silver_rows: list[dict] = []
    quarantine_rows: list[dict] = []

    stats = {
        "bronze_read": 0,
        "silver_written": 0,
        "duplicates_dropped": 0,
        "quarantined": 0,
        "pii_records_redacted": 0,
    }

    with bronze_path.open("r", encoding="utf-8") as src:
        for line in src:
            stats["bronze_read"] += 1
            envelope = json.loads(line)
            raw_payload = envelope["raw_payload"]

            # 1. JSON parsing check
            try:
                parsed = json.loads(raw_payload)
            except json.JSONDecodeError as exc:
                quarantine_rows.append(
                    {
                        "_batch_id": envelope["_batch_id"],
                        "_line_number": envelope["_line_number"],
                        "error_type": "malformed_json",
                        "error_detail": str(exc),
                        "raw_payload": raw_payload,
                    }
                )
                stats["quarantined"] += 1
                continue

            # 2. Source normalization and Pydantic data contract validation
            try:
                event = RAGTelemetryEvent.model_validate(normalize_event(parsed))
            except (AdapterError, ValidationError) as exc:
                if isinstance(exc, AdapterError):
                    error_type = "adapter_error"
                    error_detail = str(exc)
                else:
                    error_type = "contract_violation"
                    error_detail = exc.errors(include_url=False)
                quarantine_rows.append(
                    {
                        "_batch_id": envelope["_batch_id"],
                        "_line_number": envelope["_line_number"],
                        "error_type": error_type,
                        "error_detail": error_detail,
                        "raw_payload": raw_payload,
                    }
                )
                stats["quarantined"] += 1
                continue

            # 3. Deduplication on request_id
            if event.request_id in seen_request_ids:
                stats["duplicates_dropped"] += 1
                continue
            seen_request_ids.add(event.request_id)

            # 4. PII Redaction across prompt and response
            clean_prompt, prompt_pii = redact_pii(event.prompt)
            clean_response, response_pii = redact_pii(event.response)
            detected_pii = sorted(set(prompt_pii + response_pii))
            if detected_pii:
                stats["pii_records_redacted"] += 1

            # 5. Cost calculation & flattening
            cost_usd = _compute_cost(
                event.model,
                event.usage.prompt_tokens,
                event.usage.completion_tokens,
                pricing,
            )

            silver_rows.append(
                {
                    "request_id": event.request_id,
                    "timestamp_utc": event.timestamp,
                    "user_id": event.user_id,
                    "model": event.model,
                    "prompt_redacted": clean_prompt,
                    "response_redacted": clean_response,
                    "had_pii": bool(detected_pii),
                    "pii_types": ",".join(detected_pii),
                    "top_k": event.retrieval.top_k,
                    "chunks_retrieved": event.retrieval.chunks_retrieved,
                    "avg_similarity_score": event.retrieval.avg_similarity_score,
                    "prompt_tokens": event.usage.prompt_tokens,
                    "completion_tokens": event.usage.completion_tokens,
                    "total_tokens": event.usage.prompt_tokens + event.usage.completion_tokens,
                    "latency_ms": event.usage.latency_ms,
                    "estimated_cost_usd": cost_usd,
                    "feedback": event.feedback,
                    "_batch_id": envelope["_batch_id"],
                }
            )

    # Persist Quarantine DLQ
    with quarantine_path.open("w", encoding="utf-8") as qf:
        for row in quarantine_rows:
            qf.write(json.dumps(row, default=str) + "\n")

    # Persist Silver Parquet
    df = pd.DataFrame(silver_rows)
    df.to_parquet(silver_path, engine="pyarrow", index=False)
    stats["silver_written"] = len(silver_rows)

    return stats


if __name__ == "__main__":
    print(json.dumps(run_silver(), indent=2))
