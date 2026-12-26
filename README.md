# LLMOps & RAG Telemetry Audit Pipeline


![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)

![CI](https://github.com/Fausty099/llmops-rag-telemetry-pipeline/actions/workflows/ci.yml/badge.svg)

A containerized, Medallion-architecture data engineering pipeline that ingests raw, messy RAG  (Retrieval-Augmented Generation) telemetry logs, enforces **Pydantic v2** data contracts, isolates malformed payloads in a **Quarantine dead-letter queue (DLQ)**, redacts **PII**, and builds **DuckDB** analytical marts alongside a clean evaluation dataset and an interactive **Streamlit** audit dashboard.

---

## Pipeline Flowchart

```mermaid
flowchart TD
    A[Raw RAG Logs<br/>data/raw/*.jsonl] --> B[Bronze Layer<br/>src/bronze.py<br/>Immutable JSONL + Lineage Metadata]
    B --> C{JSON Parsing, Source Normalization<br/>& Pydantic v2 Validation}

    C -->|Invalid JSON / Adapter Error / Schema Violation| D[Quarantine DLQ<br/>data/quarantine/*.jsonl<br/>Error Diagnostics + Raw Payload]
    C -->|Valid Event| E[Silver Layer<br/>src/silver.py<br/>UTC Normalization + Deduplication<br/>PII Redaction + Cost Enrichment]
    E --> F[(Silver Parquet<br/>data/silver/*.parquet)]
    F --> G[Gold Layer<br/>src/gold.py<br/>DuckDB Analytical SQL]
    G --> H[(DuckDB Warehouse<br/>llmops_warehouse.duckdb<br/>Cost, Latency, RAG & PII Marts)]
    G --> I[Clean Eval Dataset<br/>data/gold/eval_dataset.jsonl<br/>PII-Free, High-Confidence]
    H --> J[Streamlit Audit UI<br/>src/app.py<br/>Port 8501]
    D --> J
    I --> J
```

---

## Architecture Breakdown

| Layer | Format | Responsibility |
| :--- | :--- | :--- |
| **Bronze** | JSONL | Immutable raw archive stamped with `_batch_id`, `_ingested_at`, and `_line_number` for full replayability. Never drops malformed records. |
| **Quarantine (DLQ)** | JSONL | Isolates malformed JSON, adapter errors, and Pydantic contract violations with error details and the original payload. |
| **Silver** | Parquet | Normalizes LiteLLM logs, validates the canonical schema, normalizes timestamps to UTC, deduplicates `request_id` retries, scrubs PII, and estimates token spend from `config/model_pricing.json`. |
| **Gold** | DuckDB + JSONL | Builds SQL analytical marts (`gold_model_cost_latency`, `gold_rag_quality_audit`, `gold_pii_audit`) and exports a PII-free `eval_dataset.jsonl` for ML evaluation or fine-tuning. |

---

## Project Structure

```text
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
│   ├── adapters/              # Source adapter interface, dispatch, and LiteLLM mapping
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
```

---

## Sample Run Results (1,045 Raw Events)

* **Bronze ingested:** 1,045 records
* **Silver written (Parquet):** 955 valid, deduplicated records
* **Duplicates dropped:** 43 upstream retry events
* **Quarantined (DLQ):** 47 malformed or contract-violating records
* **PII leaks redacted:** 151 prompts/responses scrubbed
* **Gold eval export:** 192 clean, high-confidence records (`had_pii = FALSE`, `thumbs_up`, `avg_similarity_score >= 0.75`)

### Model Cost & Latency (`gold_model_cost_latency`)

| Model | Total Requests | Total Tokens | Total Cost (USD) | Avg Latency (ms) | p95 Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **gpt-4o** | 253 | 339,597 | $1.5128 | 2,247.59 | 3,925.50 |
| **claude-3-5-sonnet** | 169 | 219,960 | $1.3792 | 2,280.40 | 3,969.52 |
| **gpt-4o-mini** | 331 | 451,885 | $0.1191 | 2,231.47 | 3,951.18 |
| **gemini-2.5-flash** | 202 | 270,434 | $0.0719 | 2,415.50 | 4,023.85 |

### RAG Retrieval Quality vs. User Feedback (`gold_rag_quality_audit`)

| Retrieval Band | Requests | Mean Similarity | Thumbs Up | Thumbs Down | Thumbs-Down Rate |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **High Similarity (>= 0.62)** | 605 | 0.7912 | 353 | 53 | **8.76%** |
| **Low Similarity (< 0.62)** | 350 | 0.5357 | 37 | 202 | **57.71%** |

---

## Instructions & Quickstart

### Prerequisites
* **Python 3.10+** (for local execution)
* **Docker** (optional, for containerized execution)

### 1. Clone & Install Locally
```bash
git clone [https://github.com/Fausty099/llmops-rag-telemetry-pipeline.git](https://github.com/Fausty099/llmops-rag-telemetry-pipeline.git)
cd llmops-rag-telemetry-pipeline
pip install -e ".[dev]"
```

### 2. Run the CLI Pipeline
Run the full end-to-end orchestrator (**Generate → Bronze → Silver → Gold**):
```bash
python -m src.pipeline
```

Or run individual stages step-by-step:
```bash
python -m src.generate_logs   # Generate synthetic messy JSONL logs
python -m src.bronze          # Archive raw logs with lineage metadata
python -m src.silver          # Validate, quarantine, deduplicate, redact PII, write Parquet
python -m src.gold            # Build DuckDB marts and export clean eval JSONL
```

### 3. Launch the Interactive Streamlit Dashboard
```bash
streamlit run src/app.py
```
Open `http://localhost:8501` in your browser and click **Run Pipeline** in the sidebar to refresh the DuckDB marts and inspect Cost/Latency, RAG Quality, PII Leakage, and Quarantine DLQ records.

### 4. Run with Docker
```bash
# Build the Docker image
docker build -t llmops-rag-pipeline .

# Launch the Streamlit dashboard on port 8501
docker run --rm -p 8501:8501 llmops-rag-pipeline

# Or run the headless CLI pipeline inside the container
docker run --rm llmops-rag-pipeline python -m src.pipeline
```

### 5. Customize Model Pricing
Token rates are externalized in `config/model_pricing.json`. Update or add models there without modifying any pipeline code.

### 6. Ingest LiteLLM Proxy Logs

Save one LiteLLM standard logging payload per line in `data/raw/rag_telemetry_raw.jsonl`. This file can also contain canonical RAG telemetry events. Supply `id` (or `request_id`), `model`, `startTime`, `endTime`, `prompt_tokens`, and `completion_tokens`. Silver recognizes the LiteLLM timing and identity fields automatically. You can also set `"source": "litellm"` on a proxy record.

The adapter uses `startTime` as the event timestamp and calculates latency in milliseconds from both timestamps. It extracts chat text from `messages` and `response`, defaults unlogged text to empty strings, and uses `anonymous` when neither an end-user nor a proxy user ID is available. Events without retrieval metadata get `top_k=1`, `chunks_retrieved=0`, and `avg_similarity_score=0.0`. Include `retrieval` and `feedback` when your export has those values.

Run the individual stages to process your export. The full demo command regenerates the raw file.

```bash
python -m src.bronze
python -m src.silver
python -m src.gold
```

### 7. Lint & Test
```bash
ruff check src tests
pytest -v
```

---

## Tech Stack

**Python 3.10+**, **Pydantic v2**,  **PyArrow / Parquet**, **DuckDB**,  **Pandas**, **Streamlit**, **Docker**, **Pytest**, **Ruff**, **GitHub Actions**



