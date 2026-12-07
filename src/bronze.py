"""Bronze layer: ingest raw JSONL lines untouched with lineage metadata."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

RAW_PATH = Path("data/raw/rag_telemetry_raw.jsonl")
BRONZE_PATH = Path("data/bronze/rag_telemetry_bronze.jsonl")


def run_bronze(
    raw_path: Path = RAW_PATH,
    bronze_path: Path = BRONZE_PATH,
    batch_id: str | None = None,
) -> dict[str, int | str]:
    """Wrap each raw line in a lineage envelope and persist to Bronze."""
    batch_id = batch_id or f"batch_{uuid.uuid4().hex[:8]}"
    ingested_at = datetime.now(timezone.utc).isoformat()
    bronze_path.parent.mkdir(parents=True, exist_ok=True)

    records_ingested = 0
    with (
        raw_path.open("r", encoding="utf-8") as src,
        bronze_path.open("w", encoding="utf-8") as dst,
    ):
        for line_number, raw_line in enumerate(src, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue

            envelope = {
                "_batch_id": batch_id,
                "_ingested_at": ingested_at,
                "_line_number": line_number,
                "raw_payload": stripped,
            }
            dst.write(json.dumps(envelope) + "\n")
            records_ingested += 1

    return {"batch_id": batch_id, "bronze_records": records_ingested}


if __name__ == "__main__":
    print(json.dumps(run_bronze(), indent=2))