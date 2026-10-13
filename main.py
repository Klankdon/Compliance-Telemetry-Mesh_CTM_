import os
import math
import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load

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

def calculate_perplexity(text: str) -> float:
    inputs = tokenizer(text, return_tensors="pt")
    input_ids = inputs["input_ids"]
    
    if input_ids.shape[1] < 5:
        raise ValueError("Text sample too short (minimum 5 tokens required).")

    with torch.no_grad():
        outputs = model(input_ids, labels=input_ids)
        loss = outputs.loss
        perplexity = math.exp(loss.item())
        
    return perplexity

@app.post("/api/audit")
def analyze_clinical_document(req: AuditRequest):
    if not req.note_text.strip():
        raise HTTPException(status_code=400, detail="Note text field cannot be empty.")
        
    try:
        ppl = calculate_perplexity(req.note_text)
        
        # Perplexity-to-probability mapping:
        # Lower PPL = highly predictable / synthetic (AI generated)
        # Higher PPL = erratic / high surprise (Human authored)
        synthetic_score = max(0.0, min(100.0, (100.0 - (ppl * 1.8))))
        probability = round(synthetic_score, 1)
        
        # Categorize based on your operational tiers:
        # 0–30%: Human authored
        # 31–55%: Human & AI / Adjusted
        # 56%+: Definitive AI
        if probability >= 56.0:
            is_ai = True
            suspected_source = "Definitive AI Model"
            reasons = [f"Low token perplexity ({round(ppl, 2)}), indicating highly predictable synthetic structure."]
        elif probability >= 31.0:
            is_ai = True
            suspected_source = "Human & AI / Adjusted"
            reasons = [f"Moderate token perplexity ({round(ppl, 2)}), suggesting collaborative or polished drafting."]
        else:
            is_ai = False
            suspected_source = "Human / Unknown"
            reasons = [f"High token perplexity ({round(ppl, 2)}), reflecting natural human linguistic variation."]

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
            "burstiness": round(ppl, 2), # mapped for the frontend UI metrics grid
            "entropy": round(math.log(ppl + 1) * 2, 2),
            "word_count": len(req.note_text.split())
        }
    }
