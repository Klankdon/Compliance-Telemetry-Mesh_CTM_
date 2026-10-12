import json
import os
import requests
from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load

load_dotenv()

app = FastAPI(title="BVI Clinical AI Audit Backend")

# Ollama Configuration (Running locally on the EliteDesk)
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "llama3.2:3b"  # Adjust if using an 8b model

# PostgreSQL Database Connection URL
# Replace with your actual database credentials
DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "postgresql://audit_admin:your_secure_password@localhost:5432/clinical_audit"
)

class AuditRequest(BaseModel):
    patient_id: str
    provider_id: str
    note_text: str

def get_db_connection():
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    return conn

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

@app.post("/api/audit")
def analyze_clinical_document(req: AuditRequest):
    system_prompt = (
        "You are an expert forensic linguist and AI-text attribution engine designed for clinical documentation review. "
        "Analyze the provided clinical note text. Determine if it is human-authored or AI-generated. "
        "Return a strict JSON response with exactly these keys: "
        "'is_ai' (boolean), "
        "'ai_probability' (float between 0.0 and 100.0 representing percentage chance of AI generation), "
        "'suspected_source' (string: 'OpenAI', 'Anthropic Claude', 'Google Gemini', 'Microsoft Copilot', or 'Human / Unknown'), "
        "'reasons' (array of 2 to 4 concise string indicators explaining stylistic or structural markers)."
    )
    
    payload = {
        "model": MODEL_NAME,
        "prompt": f"{system_prompt}\n\nClinical Note to analyze:\n{req.note_text}",
        "format": "json",
        "stream": False
    }
    
    try:
        response = requests.post(OLLAMA_URL, json=payload, timeout=60)
        if response.status_code != 200:
            raise HTTPException(status_code=500, detail="Local LLM inference service error")
        
        result_data = response.json().get("response", "{}")
        parsed_result = json.loads(result_data)
        
    except requests.exceptions.RequestException as e:
        raise HTTPException(status_code=503, detail=f"Failed to communicate with Ollama: {str(e)}")
    except json.JSONDecodeError:
        # Fallback if model outputs loose text instead of clean JSON
        parsed_result = {
            "is_ai": False,
            "ai_probability": 0.0,
            "suspected_source": "Parsing Error / Human",
            "reasons": ["Model output formatting error; defaulting to manual review."]
        }

    is_ai = parsed_result.get("is_ai", False)
    probability = float(parsed_result.get("ai_probability", 0.0))
    suspected_source = parsed_result.get("suspected_source", "Unknown")
    reasons = parsed_result.get("reasons", [])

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
        # Log database error locally but don't fail the audit response to the compliance user
        print(f"Database logging warning: {str(db_err)}")

    return {
        "is_ai": is_ai,
        "ai_probability": probability,
        "suspected_source": suspected_source,
        "reasons": reasons
    }
