"""End-to-end smoke test for Bronze -> Silver -> Gold pipeline stages."""

from pathlib import Path

from src.bronze import run_bronze
from src.generate_logs import generate_logs
from src.gold import run_gold
from src.silver import run_silver


def test_end_to_end_pipeline(tmp_path: Path) -> None:
    raw = tmp_path / "raw.jsonl"
    bronze = tmp_path / "bronze.jsonl"
    quarantine = tmp_path / "quarantine.jsonl"
    silver = tmp_path / "silver.parquet"
    warehouse = tmp_path / "warehouse.duckdb"
    eval_out = tmp_path / "eval.jsonl"

    gen_stats = generate_logs(n_records=200, output_path=raw)
    bronze_stats = run_bronze(raw_path=raw, bronze_path=bronze)
    silver_stats = run_silver(
        bronze_path=bronze,
        quarantine_path=quarantine,
        silver_path=silver,
    )
    gold_stats = run_gold(
        silver_path=silver,
        duckdb_path=warehouse,
        eval_export_path=eval_out,
    )

    assert bronze_stats["bronze_records"] == silver_stats["bronze_read"]
    assert silver_stats["silver_written"] == gen_stats["valid_generated"]
    assert silver_stats["duplicates_dropped"] == gen_stats["duplicates_injected"]
    assert silver_stats["quarantined"] == gen_stats["contract_errors_injected"]
    assert gold_stats["eval_dataset_records"] > 0
    assert eval_out.exists()