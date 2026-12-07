import os
import math
import json
import statistics
import re
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="CTM Audit Backend (Local Perplexity Engine)")

# =====================================================================
# Database Configuration
# =====================================================================
DB_USER = os.getenv("DB_USER", "ctm_admin")
DB_PASS = os.getenv("DB_PASS", "")
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "ctm_audit")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# =====================================================================
# Baseline & Model Fingerprint Loader
# =====================================================================
BASELINE_FILE = os.getenv("CTM_BASELINE_FILE", "hrt.json")
LOREBOOK_PATH = os.path.join(os.path.dirname(__file__), BASELINE_FILE)


def load_lorebook():
    if os.path.exists(LOREBOOK_PATH):
        try:
            with open(LOREBOOK_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Warning: Failed to parse {BASELINE_FILE}: {str(e)}")
    return {"facility_shorthand": [], "model_signatures": {}}


lorebook = load_lorebook()


def evaluate_lorebook_matches(text: str):
    text_lower = text.lower()
    return [
        phrase
        for phrase in lorebook.get("facility_shorthand", [])
        if phrase.lower() in text_lower
    ]


def detect_model_fingerprint(text: str):
    text_lower = text.lower()
    model_hits = {}

    signatures = lorebook.get("model_signatures", {})
    for engine_name, phrases in signatures.items():
        matched_phrases = [
            phrase for phrase in phrases if phrase.lower() in text_lower
        ]
        if matched_phrases:
            model_hits[engine_name] = matched_phrases

    if not model_hits:
        return None, []

    top_engine = max(model_hits, key=lambda k: len(model_hits[k]))
    return top_engine, model_hits[top_engine]


# =====================================================================
# Model Initialization
# =====================================================================
MODEL_ID = os.getenv("MODEL_ID", "HuggingFaceTB/SmolLM2-135M")
print(f"Loading local model {MODEL_ID} into CPU RAM...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model = AutoModelForCausalLM.from_pretrained(MODEL_ID)
model.eval()
print("Model loaded successfully.")


class AuditRequest(BaseModel):
    subject_id: str = ""
    actor_id: str = ""
    doc_type: str = ""
    content_text: str


def get_db_connection():
    if not DB_PASS and "DATABASE_URL" not in os.environ:
        raise ValueError("DB_PASS or DATABASE_URL environment variable must be set.")
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


@app.on_event("startup")
def setup_database():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id SERIAL PRIMARY KEY,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                subject_id TEXT,
                actor_id TEXT,
                is_ai BOOLEAN,
                ai_probability FLOAT,
                suspected_source VARCHAR(100),
                reasons JSONB,
                raw_content TEXT
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Database initialization warning: {str(e)}")


# =====================================================================
# Perplexity & Telemetry Metric Calculation
# =====================================================================
def compute_ppl_for_text(text: str) -> float:
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=2048)
    input_ids = inputs["input_ids"]

    if input_ids.shape[1] < 3:
        return 0.0

    with torch.no_grad():
        outputs = model(input_ids, labels=input_ids)
        loss = outputs.loss.item()
        return math.exp(loss)


def calculate_text_metrics(text: str):
    overall_ppl = compute_ppl_for_text(text)
    if overall_ppl == 0.0:
        raise ValueError("Text sample too short.")

    # Check for repetitive time/duration entries (e.g., '1.5 hours', '45 minutes')
    time_log_matches = re.findall(
        r"\b\d+(\.\d+)?\s*(hour|hours|minute|minutes|mins)\b",
        text,
        re.IGNORECASE,
    )

    # Adjust baseline PPL upward if repetitive duration logs are present
    effective_ppl = overall_ppl
    if len(time_log_matches) >= 3:
        effective_ppl += 4.0  # Normalize for repetitive duration entries

    sentences = [
        s.strip()
        for s in re.split(r"[.!?]+\s+", text)
        if len(s.strip().split()) > 3
    ]

    sentence_ppls = []
    for s in sentences:
        p = compute_ppl_for_text(s)
        if p > 0.0:
            sentence_ppls.append(p)

    burstiness = (
        round(statistics.stdev(sentence_ppls), 2)
        if len(sentence_ppls) > 1
        else 0.0
    )

    return overall_ppl, effective_ppl, burstiness


# =====================================================================
# Core Audit API Endpoint
# =====================================================================
@app.post("/api/audit")
def analyze_document(req: AuditRequest):
    if not req.content_text.strip():
        raise HTTPException(status_code=400, detail="Content text field cannot be empty.")

    try:
        raw_ppl, effective_ppl, burstiness = calculate_text_metrics(req.content_text)

        # Calibrated Curve for Local Perplexity Scoring
        synthetic_score = max(0.0, min(100.0, (100.0 - (effective_ppl * 2.1))))
        probability = round(synthetic_score, 1)

        shorthand_hits = evaluate_lorebook_matches(req.content_text)
        top_engine, matched_phrases = detect_model_fingerprint(req.content_text)

        reasons = []

        # Apply Baseline Shorthand Mitigation Unconditionally
        if shorthand_hits and not matched_phrases:
            adjustment = len(shorthand_hits) * 8.0
            probability = max(0.0, round(probability - adjustment, 1))
            reasons.append(
                f"Baseline Mitigation: Verified {len(shorthand_hits)} baseline term(s) "
                f"({', '.join(shorthand_hits[:3])}). Score reduced by {adjustment}%."
            )

        # =====================================================================
        # Parameter Thresholds
        # =====================================================================

        # TIER 1: High AI Probability (> 60.0%)
        if probability > 60.0:
            is_ai = True
            suspected_source = top_engine if top_engine else "Likely AI Model"
            reasons.extend([
                f"Low token perplexity ({round(raw_ppl, 2)}), indicating predictable synthetic text.",
                f"Sentence burstiness index: {burstiness}."
            ])
            if matched_phrases:
                reasons.append(
                    f"Fingerprint Match: Detected phrasing common to {suspected_source} "
                    f"({', '.join(matched_phrases[:2])})."
                )

        # TIER 2: Mixed / Polished AI (46.0% - 60.0%)
        elif probability >= 46.0:
            is_ai = True
            suspected_source = f"{top_engine} (Edited)" if top_engine else "Polished / Hybrid AI"
            reasons.extend([
                f"Moderate token perplexity ({round(raw_ppl, 2)}), suggesting polished or hybrid text.",
                f"Sentence variance index: {burstiness}."
            ])

        # TIER 3: Human / Baseline Authored (0.0% - 45.0%)
        else:
            is_ai = False
            suspected_source = (
                "Baseline Shorthand (Calibrated)" if shorthand_hits else "Human / Baseline"
            )
            reasons.extend([
                f"High token perplexity ({round(raw_ppl, 2)}), reflecting natural variation.",
                f"Sentence burstiness: {burstiness}."
            ])

    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Perplexity calculation error: {str(e)}")

    # Log to PostgreSQL
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO audit_logs (subject_id, actor_id, is_ai, ai_probability, suspected_source, reasons, raw_content)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                req.subject_id,
                req.actor_id,
                is_ai,
                probability,
                suspected_source,
                json.dumps(reasons),
                req.content_text,
            ),
        )
        conn.commit()
        cur.close()
        conn.close()
    except Exception as db_err:
        print(f"Database logging warning: {str(db_err)}")

    return {
        "status": "success",
        "is_ai": is_ai,
        "chance_ai_gen": probability,
        "ai_probability": probability,
        "suspected_source": suspected_source,
        "perplexity": round(raw_ppl, 2),
        "reasons": reasons,
        "metrics": {
            "burstiness": burstiness,
            "entropy": round(math.log(raw_ppl + 1) * 2, 2),
            "word_count": len(req.content_text.split()),
        },
    }
