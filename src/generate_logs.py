"""Generate synthetic, messy RAG & LLM telemetry logs in JSONL format."""

from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 42
OUTPUT_PATH = Path("data/raw/rag_telemetry_raw.jsonl")

MODELS = ["gpt-4o", "gpt-4o-mini", "claude-3-5-sonnet", "gemini-2.5-flash"]
MODEL_WEIGHTS = [0.25, 0.35, 0.20, 0.20]

CLEAN_PROMPTS = [
    "Summarize the Q3 compliance policy for remote contractors.",
    "What is our refund window for enterprise annual plans?",
    "How do I configure SSO with Okta in the admin portal?",
    "Explain the difference between Tier 1 and Tier 2 SLA response times.",
    "List the required documents for vendor onboarding.",
]

PII_PROMPTS = [
    "Check invoice #4421 for sarah.mensah@acme-corp.io and send a copy.",
    "My account phone is +233-24-555-0192, why is my API key sk-live-98a7bc65d4e3f210 failing?",
    "Update billing email to kwame.otoo@fintech.gh and card 4532-1190-8832-4410.",
    "Contact support at +1-415-890-3321 regarding user david.chen@cloudops.net.",
]

CLEAN_RESPONSES = [
    "According to the retrieved policy document, standard processing takes 5 business days.",
    "Enterprise plans include a 30-day pro-rated refund window per Section 4.2.",
    "Navigate to Settings > Security > SAML 2.0 and upload your IdP metadata XML.",
    "Tier 1 incidents receive a 15-minute response SLA; Tier 2 receives 2 hours.",
]


def _build_valid_record(rng: random.Random, base_time: datetime, offset_sec: int) -> dict:
    model = rng.choices(MODELS, weights=MODEL_WEIGHTS, k=1)[0]
    has_pii = rng.random() < 0.15

    prompt = rng.choice(PII_PROMPTS) if has_pii else rng.choice(CLEAN_PROMPTS)
    response = rng.choice(CLEAN_RESPONSES)
    if has_pii and rng.random() < 0.4:
        response += " Confirmed for user billing@acme-corp.io."

    prompt_tokens = rng.randint(120, 1800)
    completion_tokens = rng.randint(40, 650)
    latency_ms = round(rng.uniform(350.0, 4200.0), 2)
    avg_sim = round(rng.uniform(0.45, 0.96), 4)

    # Low similarity scores correlate with negative user feedback
    if avg_sim < 0.62:
        feedback = rng.choices(["thumbs_down", None, "thumbs_up"], weights=[0.6, 0.3, 0.1])[0]
    else:
        feedback = rng.choices(["thumbs_up", None, "thumbs_down"], weights=[0.55, 0.35, 0.1])[0]

    ts = (base_time + timedelta(seconds=offset_sec)).isoformat()

    return {
        "request_id": f"req_{uuid.UUID(int=rng.getrandbits(128)).hex[:12]}",
        "timestamp": ts,
        "user_id": f"usr_{rng.randint(1000, 1080)}",
        "model": model,
        "prompt": prompt,
        "response": response,
        "retrieval": {
            "top_k": 5,
            "chunks_retrieved": rng.randint(1, 5),
            "avg_similarity_score": avg_sim,
        },
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": latency_ms,
        },
        "feedback": feedback,
    }


def _corrupt_record(record: dict, rng: random.Random) -> dict:
    """Inject realistic schema/data-contract violations."""
    fault = rng.choice(["negative_latency", "bad_similarity", "missing_id", "negative_tokens"])
    bad = json.loads(json.dumps(record))  # deep copy
    if fault == "negative_latency":
        bad["usage"]["latency_ms"] = -250.0
    elif fault == "bad_similarity":
        bad["retrieval"]["avg_similarity_score"] = 1.45  # cosine similarity cannot exceed 1.0
    elif fault == "missing_id":
        del bad["request_id"]
    elif fault == "negative_tokens":
        bad["usage"]["prompt_tokens"] = -50
    return bad


def generate_logs(n_records: int = 1000, output_path: Path = OUTPUT_PATH) -> dict[str, int]:
    rng = random.Random(SEED)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    base_time = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    lines: list[str] = []
    valid_pool: list[dict] = []

    stats = {"valid_generated": 0, "duplicates_injected": 0, "contract_errors_injected": 0}

    for i in range(n_records):
        rec = _build_valid_record(rng, base_time, offset_sec=i * rng.randint(15, 90))

        roll = rng.random()
        if roll < 0.05:
            bad = _corrupt_record(rec, rng)
            lines.append(json.dumps(bad))
            stats["contract_errors_injected"] += 1
        else:
            lines.append(json.dumps(rec))
            valid_pool.append(rec)
            stats["valid_generated"] += 1

            # 5% chance of an upstream retry emitting a duplicate request_id
            if rng.random() < 0.05:
                lines.append(json.dumps(rec))
                stats["duplicates_injected"] += 1

    # Inject 2 raw malformed JSON lines (simulating truncated network writes)
    lines.append('{"request_id": "req_broken_001", "model": "gpt-4o", "usage": {')
    lines.append("NOT_EVEN_JSON_PAYLOAD")
    stats["contract_errors_injected"] += 2

    rng.shuffle(lines)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stats


if __name__ == "__main__":
    summary = generate_logs()
    print(f"Wrote synthetic logs to {OUTPUT_PATH}")
    print(json.dumps(summary, indent=2))