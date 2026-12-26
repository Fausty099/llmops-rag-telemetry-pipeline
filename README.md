=== LLMOps & RAG Telemetry Audit Pipeline ===
Contributors: Fausty099
Tags: llmops, rag, telemetry, medallion-architecture, pydantic, duckdb, parquet, streamlit, docker
Requires at least: Python 3.10
Tested up to: Python 3.12
Stable tag: 1.0.0
License: MIT

== Description ==

A containerized, Medallion-architecture data engineering pipeline that ingests raw, messy RAG (Retrieval-Augmented Generation) telemetry logs, enforces Pydantic v2 data contracts, isolates malformed payloads in a Quarantine dead-letter queue (DLQ), redacts PII, and builds DuckDB analytical marts alongside a clean evaluation dataset and an interactive Streamlit audit dashboard.

Tech Stack: Python 3.10+, Pydantic v2, PyArrow / Parquet, DuckDB, Pandas, Streamlit, Docker, Pytest, Ruff, GitHub Actions.

= End-to-End Pipeline Flow =

1. Raw RAG Logs (`data/raw/*.jsonl`) enter the Bronze Layer (`src/bronze.py`) as immutable JSONL stamped with lineage metadata.
2. Records undergo JSON parsing, source normalization, and Pydantic v2 validation.
3. Invalid JSON, adapter errors, and schema violations route to the Quarantine DLQ (`data/quarantine/*.jsonl`) with error diagnostics and the raw payload.
4. Valid events move to the Silver Layer (`src/silver.py`) for UTC normalization, deduplication, PII redaction, and cost enrichment, writing to Silver Parquet (`data/silver/*.parquet`).
5. The Gold Layer (`src/gold.py`) executes DuckDB analytical SQL to populate the DuckDB Warehouse (`llmops_warehouse.duckdb` — Cost, Latency, RAG & PII marts) and export a PII-free, high-confidence evaluation dataset (`data/gold/eval_dataset.jsonl`).
6. The Streamlit Audit UI (`src/app.py` on Port 8501) reads from the DuckDB Warehouse, Quarantine DLQ, and Clean Eval Dataset.

== Architecture Breakdown ==

= Bronze (JSONL) =
* Immutable raw archive stamped with `_batch_id`, `_ingested_at`, and `_line_number` for full replayability. Never drops malformed records.

= Quarantine / DLQ (JSONL) =
* Isolates malformed JSON, adapter errors, and Pydantic contract violations with error details and the original payload.

= Silver (Parquet) =
* Normalizes LiteLLM logs, validates the canonical schema, normalizes timestamps to UTC, deduplicates `request_id` retries, scrubs PII, and estimates token spend from `config/model_pricing.json`.

= Gold (DuckDB + JSONL) =
* Builds SQL analytical marts (`gold_model_cost_latency`, `gold_rag_quality_audit`, `gold_pii_audit`) and exports a PII-free `eval_dataset.jsonl` for ML evaluation or fine-tuning.

== Sample Run Results (1,045 Raw Events) ==

* Bronze ingested: 1,045 records
* Silver written (Parquet): 955 valid, deduplicated records
* Duplicates dropped: 43 upstream retry events
* Quarantined (DLQ): 47 malformed or contract-violating records
* PII leaks redacted: 151 prompts/responses scrubbed
* Gold eval export: 192 clean, high-confidence records (`had_pii = FALSE`, `thumbs_up`, `avg_similarity_score >= 0.75`)

= Model Cost & Latency (`gold_model_cost_latency`) =

* gpt-4o: 253 requests | 339,597 tokens | $1.5128 total cost | 2,247.59 ms avg latency | 3,925.50 ms p95 latency
* claude-3-5-sonnet: 169 requests | 219,960 tokens | $1.3792 total cost | 2,280.40 ms avg latency | 3,969.52 ms p95 latency
* gpt-4o-mini: 331 requests | 451,885 tokens | $0.1191 total cost | 2,231.47 ms avg latency | 3,951.18 ms p95 latency
* gemini-2.5-flash: 202 requests | 270,434 tokens | $0.0719 total cost | 2,415.50 ms avg latency | 4,023.85 ms p95 latency

= RAG Retrieval Quality vs. User Feedback (`gold_rag_quality_audit`) =

* High Similarity (>= 0.62): 605 requests | 0.7912 mean similarity | 353 thumbs up | 53 thumbs down | 8.76% thumbs-down rate
* Low Similarity (< 0.62): 350 requests | 0.5357 mean similarity | 37 thumbs up | 202 thumbs down | 57.71% thumbs-down rate

== Installation ==

= Prerequisites =

* Python 3.10+ (for local execution)
* Docker (optional, for containerized execution)

= 1. Clone & Install Locally =

    git clone https://github.com/Fausty099/llmops-rag-telemetry-pipeline.git
    cd llmops-rag-telemetry-pipeline
    pip install -e ".[dev]"

= 2. Run the CLI Pipeline =

Run the full end-to-end orchestrator (Generate -> Bronze -> Silver -> Gold):

    python -m src.pipeline

Or run individual stages step-by-step:

    python -m src.generate_logs   # Generate synthetic messy JSONL logs
    python -m src.bronze          # Archive raw logs with lineage metadata
    python -m src.silver          # Validate, quarantine, deduplicate, redact PII, write Parquet
    python -m src.gold            # Build DuckDB marts and export clean eval JSONL

= 3. Launch the Interactive Streamlit Dashboard =

    streamlit run src/app.py

Open `http://localhost:8501` in your browser and click "Run Pipeline" in the sidebar to refresh the DuckDB marts and inspect Cost/Latency, RAG Quality, PII Leakage, and Quarantine DLQ records.

= 4. Run with Docker =

    # Build the Docker image
    docker build -t llmops-rag-pipeline .

    # Launch the Streamlit dashboard on port 8501
    docker run --rm -p 8501:8501 llmops-rag-pipeline

    # Or run the headless CLI pipeline inside the container
    docker run --rm llmops-rag-pipeline python -m src.pipeline

= 5. Customize Model Pricing =

Token rates are externalized in `config/model_pricing.json`. Update or add models there without modifying any pipeline code.

= 6. Ingest LiteLLM Proxy Logs =

Save one LiteLLM standard logging payload per line in `data/raw/rag_telemetry_raw.jsonl`. This file can also contain canonical RAG telemetry events. Supply `id` (or `request_id`), `model`, `startTime`, `endTime`, `prompt_tokens`, and `completion_tokens`. Silver recognizes the LiteLLM timing and identity fields automatically. You can also set `"source": "litellm"` on a proxy record.

The adapter uses `startTime` as the event timestamp and calculates latency in milliseconds from both timestamps. It extracts chat text from `messages` and `response`, defaults unlogged text to empty strings, and uses `anonymous` when neither an end-user nor a proxy user ID is available. Events without retrieval metadata get `top_k=1`, `chunks_retrieved=0`, and `avg_similarity_score=0.0`. Include `retrieval` and `feedback` when your export has those values.

Run the individual stages to process your export (the full demo command regenerates the raw file):

    python -m src.bronze
    python -m src.silver
    python -m src.gold

= 7. Lint & Test =

    ruff check src tests
    pytest -v

== Project Structure ==

    llmops-rag-telemetry-pipeline/
    ├── .github/
    │   └── workflows/
    │       └── ci.yml              # Automated Ruff lint + Pytest CI on push/PR
    ├── config/
    │   └── model_pricing.json      # Externalized per-1K input/output token pricing
    ├── data/                       # Git-ignored Medallion storage zones (.gitkeep tracked)
    │   ├── raw/                    # Incoming synthetic RAG telemetry logs
    │   ├── bronze/                 # Immutable raw archive with lineage envelope
    │   ├── quarantine/             # Dead-letter queue for failed contracts
    │   ├── silver/                 # Validated, deduplicated, PII-redacted Parquet
    │   └── gold/                   # DuckDB warehouse + clean eval JSONL
    ├── src/
    │   ├── __init__.py
    │   ├── adapters/               # Source adapter interface, dispatch, and LiteLLM mapping
    │   ├── generate_logs.py        # Deterministic synthetic generator (SEED=42) with anomalies
    │   ├── contracts.py            # Pydantic v2 schemas and UTC validators
    │   ├── pii_redactor.py         # Ordered regex PII scrubber with leak-type tracking
    │   ├── bronze.py               # Raw ingestion + metadata stamping
    │   ├── silver.py               # Validation, DLQ routing, dedup, redaction, Parquet write
    │   ├── gold.py                 # DuckDB SQL marts + clean eval JSONL export
    │   ├── pipeline.py             # Single-command end-to-end CLI orchestrator
    │   └── app.py                  # Interactive Streamlit dashboard
    ├── tests/
    │   ├── test_adapters.py        # LiteLLM normalization and mixed-source ingestion tests
    │   ├── test_contracts.py       # Schema & validator unit tests
    │   ├── test_pii_redactor.py    # PII masking & clean-text unit tests
    │   └── test_pipeline.py        # End-to-end isolated smoke test (tmp_path)
    ├── Dockerfile                  # Containerized runtime for Streamlit UI & CLI
    ├── .dockerignore
    ├── .gitignore
    ├── pyproject.toml              # Package metadata, dependencies, Ruff & Pytest config
    └── README.md
