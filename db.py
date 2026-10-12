import os
import psycopg2
from psycopg2.extras import RealDictCursor

# Connect via local environment or direct Tailscale IP
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_NAME = os.getenv("DB_NAME", "bvi_compliance")
DB_USER = os.getenv("DB_USER", "audit_admin")
DB_PASS = os.getenv("DB_PASS", "SecurePassword123!")


def get_db_connection():
  return psycopg2.connect(
      host=DB_HOST,
      database=DB_NAME,
      user=DB_USER,
      password=DB_PASS,
      port=5432,
      cursor_factory=RealDictCursor,
  )


def init_db():
  query = """
    CREATE TABLE IF NOT EXISTS clinical_audit_logs (
        id SERIAL PRIMARY KEY,
        patient_id VARCHAR(64) NOT NULL,
        provider_id VARCHAR(64) NOT NULL,
        document_text TEXT NOT NULL,
        ai_risk_score NUMERIC(3, 2) NOT NULL,
        compliance_flag BOOLEAN DEFAULT FALSE,
        reasons JSONB,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );
    CREATE INDEX IF NOT EXISTS idx_compliance_flag ON clinical_audit_logs(compliance_flag);
    """
  conn = get_db_connection()
  with conn.cursor() as cur:
    cur.execute(query)
    conn.commit()
  conn.close()


def save_audit_record(
    patient_id: str,
    provider_id: str,
    text: str,
    score: float,
    flagged: bool,
    reasons: list,
):
  import json

  query = """
    INSERT INTO clinical_audit_logs (patient_id, provider_id, document_text, ai_risk_score, compliance_flag, reasons)
    VALUES (%s, %s, %s, %s, %s, %s)
    RETURNING id;
    """
  conn = get_db_connection()
  with conn.cursor() as cur:
    cur.execute(
        query,
        (
            patient_id,
            provider_id,
            text,
            score,
            flagged,
            json.dumps(reasons),
        ),
    )
    audit_id = cur.fetchone()["id"]
    conn.commit()
  conn.close()
  return audit_id
