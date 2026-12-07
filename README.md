# LLMOps & RAG Telemetry Audit Pipeline

![CI](https://github.com/Fausty099/llmops-rag-telemetry-pipeline/actions/workflows/ci.yml/badge.svg)

A Medallion-architecture data engineering pipeline that ingests raw, messy RAG (Retrieval-Augmented Generation) telemetry logs, enforces Pydantic v2 data contracts, isolates malformed payloads in a Quarantine dead-letter queue, redacts PII, and builds DuckDB analytical marts alongside a clean evaluation dataset.

## Architecture

| Layer | Format | Responsibility |
| :--- | :--- | :--- |
| **Bronze** | JSONL | Immutable raw archive stamped with `_batch_id`, `_ingested_at`, and `_line_number` for full replayability. |
| **Quarantine (DLQ)** | JSONL | Isolates malformed JSON and Pydantic contract violations alongside exact error diagnostics. |
| **Silver** | Parquet | Validates schemas, normalizes timestamps to UTC, deduplicates `request_id`, redacts PII (emails, phones, cards, API keys), and computes token costs from `config/model_pricing.json`. |
| **Gold** | DuckDB + JSONL | Builds SQL analytical marts (`gold_model_cost_latency`, `gold_rag_quality_audit`, `gold_pii_audit`) and exports a PII-free `eval_dataset.jsonl` for ML evaluation. |

## Sample Run Results (1,045 Raw Events)

* **Bronze ingested:** 1,045 records
* **Silver written (Parquet):** 955 valid, deduplicated records
* **Duplicates dropped:** 43 upstream retry events
* **Quarantined (DLQ):** 47 malformed or contract-violating records
* **PII leaks redacted:** 151 prompts/responses scrubbed
* **Gold eval export:** 192 clean, high-confidence records (`had_pii = FALSE`, `thumbs_up`, `avg_similarity_score >= 0.75`)

### RAG Retrieval Quality vs. User Feedback (`gold_rag_quality_audit`)

| Retrieval Band | Requests | Mean Similarity | Thumbs Up | Thumbs Down | Thumbs-Down Rate |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **High Similarity (>= 0.62)** | 605 | 0.7912 | 353 | 53 | **8.76%** |
| **Low Similarity (< 0.62)** | 350 | 0.5357 | 37 | 202 | **57.71%** |

## Quickstart

```bash
# 1. Install in editable mode with dev dependencies
pip install -e ".[dev]"

# 2. Run the full end-to-end pipeline (Generate -> Bronze -> Silver -> Gold)
python -m src.pipeline

# 3. Run linter and automated test suite
ruff check src tests && pytest -v