"""Interactive Streamlit dashboard for the LLMOps & RAG Telemetry Audit Pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from src.pipeline import run_pipeline

DUCKDB_PATH = Path("data/gold/llmops_warehouse.duckdb")
QUARANTINE_PATH = Path("data/quarantine/rag_telemetry_quarantine.jsonl")
EVAL_PATH = Path("data/gold/eval_dataset.jsonl")

st.set_page_config(
    page_title="LLMOps & RAG Telemetry Audit",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("LLMOps & RAG Telemetry Audit Pipeline")
st.caption("Medallion Architecture: Bronze (JSONL) -> Silver (Parquet + PII Redaction) -> Gold (DuckDB)")

# Sidebar controls
with st.sidebar:
    st.header("Pipeline Controls")
    st.write("Run the full end-to-end pipeline to regenerate logs and refresh DuckDB marts.")
    if st.button("Run Pipeline", type="primary", use_container_width=True):
        with st.spinner("Running Generate -> Bronze -> Silver -> Gold..."):
            report = run_pipeline(regenerate_raw=True)
            st.session_state["last_report"] = report
        st.success("Pipeline completed.")

    st.divider()
    st.markdown("**Architecture Layers**")
    st.markdown("- **Bronze:** Immutable raw JSONL\n- **Quarantine:** Failed Pydantic contracts\n- **Silver:** Redacted Parquet\n- **Gold:** DuckDB marts + Eval JSONL")

# Auto-run once if warehouse doesn't exist yet
if not DUCKDB_PATH.exists():
    st.info("No warehouse found yet. Click **Run Pipeline** in the sidebar to generate data.")
    st.stop()

# Top KPI row (from last run report if available)
if "last_report" in st.session_state:
    rep = st.session_state["last_report"]
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Bronze Ingested", rep["bronze"]["bronze_records"])
    c2.metric("Silver Validated", rep["silver"]["silver_written"])
    c3.metric("Duplicates Dropped", rep["silver"]["duplicates_dropped"])
    c4.metric("Quarantined (DLQ)", rep["silver"]["quarantined"])
    c5.metric("PII Redacted", rep["silver"]["pii_records_redacted"])
    st.divider()

# Query DuckDB Gold tables
with duckdb.connect(str(DUCKDB_PATH), read_only=True) as con:
    cost_df = con.execute("SELECT * FROM gold_model_cost_latency").fetchdf()
    rag_df = con.execute("SELECT * FROM gold_rag_quality_audit").fetchdf()
    pii_df = con.execute("SELECT * FROM gold_pii_audit").fetchdf()

tab_cost, tab_rag, tab_pii, tab_dlq = st.tabs(
    ["Cost & Latency", "RAG Quality Audit", "PII Leakage", "Quarantine & Eval"]
)

with tab_cost:
    st.subheader("Model Spend & Latency (p95)")
    st.dataframe(cost_df, use_container_width=True, hide_index=True)
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Total Cost (USD) by Model**")
        st.bar_chart(cost_df.set_index("model")["total_cost_usd"])
    with col2:
        st.markdown("**p95 Latency (ms) by Model**")
        st.bar_chart(cost_df.set_index("model")["p95_latency_ms"])

with tab_rag:
    st.subheader("Retrieval Similarity vs. User Feedback")
    st.dataframe(rag_df, use_container_width=True, hide_index=True)
    st.markdown("**Thumbs-Down Rate (%) by Similarity Band**")
    st.bar_chart(rag_df.set_index("retrieval_band")["thumbs_down_rate_pct"])

with tab_pii:
    st.subheader("PII Redaction Audit by Model")
    st.dataframe(pii_df, use_container_width=True, hide_index=True)

with tab_dlq:
    col_q, col_e = st.columns(2)
    with col_q:
        st.subheader("Quarantine DLQ Sample")
        if QUARANTINE_PATH.exists():
            q_rows = [
                json.loads(line)
                for line in QUARANTINE_PATH.read_text(encoding="utf-8").splitlines()[:15]
            ]
            st.dataframe(pd.DataFrame(q_rows)[["_line_number", "error_type", "raw_payload"]], use_container_width=True, hide_index=True)
    with col_e:
        st.subheader("Clean Eval Dataset Sample")
        if EVAL_PATH.exists():
            e_rows = [
                json.loads(line)
                for line in EVAL_PATH.read_text(encoding="utf-8").splitlines()[:15]
            ]
            st.dataframe(pd.DataFrame(e_rows), use_container_width=True, hide_index=True)