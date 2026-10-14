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

app = FastAPI(title="BVI Clinical AI Audit Backend (Local Perplexity Engine)")

# =====================================================================
# Database Configuration
# =====================================================================
DB_USER = os.getenv("DB_USER", "audit_admin")
DB_PASS = os.getenv("DB_PASS", "SecurePassword123!")
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "clinical_audit")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql://{DB_USER}:{DB_PASS}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# =====================================================================
# Lorebook & Model Fingerprint Loader
# =====================================================================
LOREBOOK_PATH = os.path.join(os.path.dirname(__file__), "bvi_lorebook.json")

def load_lorebook():
    if os.path.exists(LOREBOOK_PATH):
        try:
            with open(LOREBOOK_PATH, "r") as f:
                return json.load(f)
        except Exception as e:
            print(f"Warning: Failed to parse bvi_lorebook.json: {str(e)}")
    return {"facility_shorthand": [], "model_signatures": {}}

lorebook = load_lorebook()

def evaluate_lorebook_matches(text: str):
    text_lower = text.lower()
    return [
        phrase for phrase in lorebook.get("facility_shorthand", []) 
        if phrase.lower() in text_lower
    ]

def detect_model_fingerprint(text: str):
    text_lower = text.lower()
    model_hits = {}

    signatures = lorebook.get("model_signatures", {})
    for engine_name, phrases in signatures.items():
        matched_phrases = [phrase for phrase in phrases if phrase.lower() in text_lower]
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
    patient_id: str
    provider_id: str
    note_text: str

def get_db_connection():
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
                patient_id TEXT,
                provider_id TEXT,
                is_ai BOOLEAN,
                ai_probability FLOAT,
                suspected_source VARCHAR(100),
                reasons JSONB,
                raw_note TEXT
            );
        """)
        conn.commit()
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Database initialization warning: {str(e)}")

# =====================================================================
# Perplexity & EHR Metric Calculation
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

    # Check for repetitive EHR billing time logs (e.g., '1.5 hours of', '45 minutes of')
    time_log_matches = re.findall(r'\b\d+(\.\d+)?\s*(hour|hours|minute|minutes|mins)\b', text, re.IGNORECASE)
    
    # Adjust baseline PPL upward if standard EHR time tracking is present
    effective_ppl = overall_ppl
    if len(time_log_matches) >= 3:
        effective_ppl += 4.0  # Normalize for standard billing structures

    sentences = [s.strip() for s in re.split(r'[.!?]+\s+', text) if len(s.strip().split()) > 3]

    sentence_ppls = []
    for s in sentences:
        p = compute_ppl_for_text(s)
        if p > 0.0:
            sentence_ppls.append(p)

    burstiness = round(statistics.stdev(sentence_ppls), 2) if len(sentence_ppls) > 1 else 0.0

    return overall_ppl, effective_ppl, burstiness

# =====================================================================
# Core Audit API Endpoint
# =====================================================================
@app.post("/api/audit")
def analyze_clinical_document(req: AuditRequest):
    if not req.note_text.strip():
        raise HTTPException(status_code=400, detail="Note text field cannot be empty.")

    try:
        raw_ppl, effective_ppl, burstiness = calculate_text_metrics(req.note_text)

        # Calibrated Curve for Clinical Shorthand on SmolLM2-135M
        synthetic_score = max(0.0, min(100.0, (100.0 - (effective_ppl * 2.1))))
        probability = round(synthetic_score, 1)

        shorthand_hits = evaluate_lorebook_matches(req.note_text)
        top_engine, matched_phrases = detect_model_fingerprint(req.note_text)

        reasons = []

        # Apply Lorebook Shorthand Mitigation Unconditionally
        if shorthand_hits and not matched_phrases:
            adjustment = len(shorthand_hits) * 8.0
            probability = max(0.0, round(probability - adjustment, 1))
            reasons.append(
                f"Lorebook Mitigation: Verified {len(shorthand_hits)} facility shorthand term(s) "
                f"({', '.join(shorthand_hits[:3])}). Score reduced by {adjustment}%."
            )

        # =====================================================================
        # Updated Parameter Thresholds
        # =====================================================================
        
        # TIER 1: Definitely AI (> 60.0%)
        if probability > 60.0:
            is_ai = True
            suspected_source = top_engine if top_engine else "Definitive AI Model"
            reasons.extend([
                f"Low token perplexity ({round(raw_ppl, 2)}), indicating highly predictable synthetic text.",
                f"Sentence burstiness index: {burstiness}."
            ])
            if matched_phrases:
                reasons.append(
                    f"Fingerprint Match: Detected vocabulary common to {suspected_source} "
                    f"({', '.join(matched_phrases[:2])})."
                )

        # TIER 2: Human Polished AI / Hybrid (46.0% - 60.0%)
        elif probability >= 46.0:
            is_ai = True
            suspected_source = f"{top_engine} (Edited)" if top_engine else "Human Polished AI"
            reasons.extend([
                f"Moderate token perplexity ({round(raw_ppl, 2)}), suggesting polished AI or hybrid drafting.",
                f"Sentence variance index: {burstiness}."
            ])

        # TIER 3: Human Authored (0.0% - 45.0%)
        else:
            is_ai = False
            suspected_source = "Human Shorthand (Lorebook Calibrated)" if shorthand_hits else "Human / Unknown"
            reasons.extend([
                f"High token perplexity ({round(raw_ppl, 2)}), reflecting natural human linguistic variation.",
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
            INSERT INTO audit_logs (patient_id, provider_id, is_ai, ai_probability, suspected_source, reasons, raw_note)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (req.patient_id, req.provider_id, is_ai, probability, suspected_source, json.dumps(reasons), req.note_text)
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
            "word_count": len(req.note_text.split())
        }
    }
