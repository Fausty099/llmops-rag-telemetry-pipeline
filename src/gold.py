"""Gold layer: build DuckDB analytical marts and export a clean, PII-free eval dataset."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

SILVER_PATH = Path("data/silver/rag_telemetry_silver.parquet")
DUCKDB_PATH = Path("data/gold/llmops_warehouse.duckdb")
EVAL_EXPORT_PATH = Path("data/gold/eval_dataset.jsonl")


def run_gold(
    silver_path: Path = SILVER_PATH,
    duckdb_path: Path = DUCKDB_PATH,
    eval_export_path: Path = EVAL_EXPORT_PATH,
) -> dict[str, int | list[dict]]:
    """Build Gold tables in DuckDB from Silver Parquet and export clean eval JSONL."""
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    eval_export_path.parent.mkdir(parents=True, exist_ok=True)

    silver_str = silver_path.as_posix()

    with duckdb.connect(str(duckdb_path)) as con:
        # 1. Cost & Latency Mart (includes p95 latency via quantile_cont)
        con.execute(
            f"""
            CREATE OR REPLACE TABLE gold_model_cost_latency AS
            SELECT
                model,
                COUNT(*) AS total_requests,
                SUM(total_tokens) AS total_tokens,
                ROUND(SUM(estimated_cost_usd), 4) AS total_cost_usd,
                ROUND(AVG(latency_ms), 2) AS avg_latency_ms,
                ROUND(quantile_cont(latency_ms, 0.95), 2) AS p95_latency_ms
            FROM read_parquet('{silver_str}')
            GROUP BY model
            ORDER BY total_cost_usd DESC;
            """
        )

        # 2. RAG Retrieval Quality vs User Feedback Mart
        con.execute(
            f"""
            CREATE OR REPLACE TABLE gold_rag_quality_audit AS
            SELECT
                CASE
                    WHEN avg_similarity_score < 0.62 THEN 'low_similarity (<0.62)'
                    ELSE 'high_similarity (>=0.62)'
                END AS retrieval_band,
                COUNT(*) AS total_requests,
                ROUND(AVG(avg_similarity_score), 4) AS mean_similarity,
                SUM(CASE WHEN feedback = 'thumbs_up' THEN 1 ELSE 0 END) AS thumbs_up,
                SUM(CASE WHEN feedback = 'thumbs_down' THEN 1 ELSE 0 END) AS thumbs_down,
                ROUND(
                    100.0 * SUM(CASE WHEN feedback = 'thumbs_down' THEN 1 ELSE 0 END)
                    / NULLIF(COUNT(*), 0),
                    2
                ) AS thumbs_down_rate_pct
            FROM read_parquet('{silver_str}')
            GROUP BY retrieval_band
            ORDER BY retrieval_band;
            """
        )

        # 3. PII Leakage Audit Mart
        con.execute(
            f"""
            CREATE OR REPLACE TABLE gold_pii_audit AS
            SELECT
                model,
                COUNT(*) AS total_requests,
                SUM(CASE WHEN had_pii THEN 1 ELSE 0 END) AS pii_flagged_requests,
                ROUND(
                    100.0 * SUM(CASE WHEN had_pii THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0),
                    2
                ) AS pii_leak_rate_pct
            FROM read_parquet('{silver_str}')
            GROUP BY model
            ORDER BY pii_flagged_requests DESC;
            """
        )

        # 4. Export clean, high-signal, PII-free evaluation dataset (JSONL)
        eval_rows = con.execute(
            f"""
            SELECT
                request_id,
                model,
                prompt_redacted AS prompt,
                response_redacted AS response,
                avg_similarity_score
            FROM read_parquet('{silver_str}')
            WHERE had_pii = FALSE
              AND feedback = 'thumbs_up'
              AND avg_similarity_score >= 0.75
            ORDER BY avg_similarity_score DESC;
            """
        ).fetchall()

        with eval_export_path.open("w", encoding="utf-8") as f:
            for req_id, model, prompt, response, sim in eval_rows:
                f.write(
                    json.dumps(
                        {
                            "request_id": req_id,
                            "model": model,
                            "prompt": prompt,
                            "response": response,
                            "avg_similarity_score": sim,
                        }
                    )
                    + "\n"
                )

        cost_summary = con.execute("SELECT * FROM gold_model_cost_latency").fetchdf().to_dict("records")
        rag_summary = con.execute("SELECT * FROM gold_rag_quality_audit").fetchdf().to_dict("records")

    return {
        "eval_dataset_records": len(eval_rows),
        "model_cost_latency": cost_summary,
        "rag_quality_audit": rag_summary,
    }


if __name__ == "__main__":
    print(json.dumps(run_gold(), indent=2))