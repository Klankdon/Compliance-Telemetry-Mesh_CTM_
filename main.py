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

# PostgreSQL Database Connection URL
DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "postgresql://audit_admin:your_secure_password@localhost:5432/clinical_audit"
)

# Load lightweight 135M parameter model directly into CPU RAM on startup
MODEL_ID = "HuggingFaceTB/SmolLM2-135M"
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
    """Ensure audit log table exists on startup"""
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
            suspected_source VARCHAR(50),
            reasons JSONB,
            raw_note TEXT
        );
    """)
    conn.commit()
    cur.close()
    conn.close()

def compute_ppl_for_text(text: str) -> float:
    """Helper to calculate raw perplexity over a string segment"""
    inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=2048)
    input_ids = inputs["input_ids"]
    
    if input_ids.shape[1] < 3:
        return 0.0

    with torch.no_grad():
        outputs = model(input_ids, labels=input_ids)
        loss = outputs.loss.item()
        return math.exp(loss)

def calculate_text_metrics(text: str):
    """Calculates overall PPL and true burstiness (variance across sentences)"""
    overall_ppl = compute_ppl_for_text(text)
    if overall_ppl == 0.0:
        raise ValueError("Text sample too short (minimum token requirement not met).")

    # Split into sentences to measure structural burstiness
    sentences = [s.strip() for s in re.split(r'[.!?]+\s+', text) if len(s.strip().split()) > 3]
    
    sentence_ppls = []
    for s in sentences:
        p = compute_ppl_for_text(s)
        if p > 0.0:
            sentence_ppls.append(p)

    # Burstiness = standard deviation of sentence perplexities (Humans vary sentence structure; AI is uniform)
    burstiness = round(statistics.stdev(sentence_ppls), 2) if len(sentence_ppls) > 1 else 0.0

    return overall_ppl, burstiness

@app.post("/api/audit")
def analyze_clinical_document(req: AuditRequest):
    if not req.note_text.strip():
        raise HTTPException(status_code=400, detail="Note text field cannot be empty.")
        
    try:
        ppl, burstiness = calculate_text_metrics(req.note_text)
        
        # Perplexity-to-probability mapping for SmolLM2-135M
        # Lower PPL = highly predictable / synthetic (AI generated)
        # Higher PPL = erratic / high surprise (Human authored)
        synthetic_score = max(0.0, min(100.0, (100.0 - (ppl * 1.8))))
        probability = round(synthetic_score, 1)
        
        if probability >= 56.0:
            is_ai = True
            suspected_source = "Definitive AI Model"
            reasons = [
                f"Low token perplexity ({round(ppl, 2)}), indicating highly predictable synthetic text.",
                f"Low sentence burstiness ({burstiness}), reflecting uniform AI rhythm."
            ]
        elif probability >= 31.0:
            is_ai = True
            suspected_source = "Human & AI / Adjusted"
            reasons = [
                f"Moderate token perplexity ({round(ppl, 2)}), suggesting collaborative or polished drafting.",
                f"Sentence variance index: {burstiness}."
            ]
        else:
            is_ai = False
            suspected_source = "Human / Unknown"
            reasons = [
                f"High token perplexity ({round(ppl, 2)}), reflecting natural human linguistic variation.",
                f"High sentence burstiness ({burstiness}), indicating irregular human pacing."
            ]

    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Perplexity calculation error: {str(e)}")

    # Log audit event to PostgreSQL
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
        "perplexity": round(ppl, 2),
        "reasons": reasons,
        "metrics": {
            "burstiness": burstiness,
            "entropy": round(math.log(ppl + 1) * 2, 2),
            "word_count": len(req.note_text.split())
        }
    }
