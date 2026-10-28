import os
import json
import psycopg2
from psycopg2.extras import RealDictCursor

# Database Connection Settings
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_NAME = os.getenv("DB_NAME", "clinical_audit")
DB_USER = os.getenv("DB_USER", "audit_admin")
DB_PASS = os.getenv("DB_PASS", "SecurePassword123!")


def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASS,
        cursor_factory=RealDictCursor,
    )


def init_db():
    """Initializes both live production audit logs and the shadow/staging tables."""
    query = """
    -- Live Production Audit Table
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
    CREATE INDEX IF NOT EXISTS idx_is_ai ON audit_logs(is_ai);
    CREATE INDEX IF NOT EXISTS idx_provider_id ON audit_logs(provider_id);

    -- Shadow / Staging Evaluation Table
    CREATE TABLE IF NOT EXISTS audit_logs_staging (
        id SERIAL PRIMARY KEY,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        audit_log_id INT REFERENCES audit_logs(id) ON DELETE CASCADE,
        patient_id TEXT,
        provider_id TEXT,
        staging_is_ai BOOLEAN,
        staging_ai_probability FLOAT,
        live_ai_probability FLOAT,
        score_delta FLOAT,
        suspected_source VARCHAR(50),
        reasons JSONB,
        run_status VARCHAR(20) DEFAULT 'SUCCESS',
        error_message TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_staging_status ON audit_logs_staging(run_status);
    """
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute(query)
        conn.commit()
    conn.close()


def save_audit_record(
    patient_id: str,
    provider_id: str,
    raw_note: str,
    is_ai: bool,
    ai_probability: float,
    suspected_source: str,
    reasons: list,
) -> int:
    """Saves a primary live audit record and returns its generated ID."""
    query = """
    INSERT INTO audit_logs (patient_id, provider_id, raw_note, is_ai, ai_probability, suspected_source, reasons)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    RETURNING id;
    """
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute(
            query,
            (
                patient_id,
                provider_id,
                raw_note,
                is_ai,
                ai_probability,
                suspected_source,
                json.dumps(reasons),
            ),
        )
        audit_id = cur.fetchone()["id"]
        conn.commit()
    conn.close()
    return audit_id


def save_staging_record(
    audit_log_id: int,
    patient_id: str,
    provider_id: str,
    staging_is_ai: bool,
    staging_ai_probability: float,
    live_ai_probability: float,
    suspected_source: str,
    reasons: list,
    run_status: str = "SUCCESS",
    error_message: str = None,
):
    """Saves a parallel shadow audit result generated during a training.json run."""
    score_delta = round(abs(staging_ai_probability - live_ai_probability), 4) if staging_ai_probability is not None else 0.0

    query = """
    INSERT INTO audit_logs_staging (
        audit_log_id, patient_id, provider_id, staging_is_ai,
        staging_ai_probability, live_ai_probability, score_delta,
        suspected_source, reasons, run_status, error_message
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
    """
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute(
            query,
            (
                audit_log_id,
                patient_id,
                provider_id,
                staging_is_ai,
                staging_ai_probability,
                live_ai_probability,
                score_delta,
                suspected_source,
                json.dumps(reasons),
                run_status,
                error_message,
            ),
        )
        conn.commit()
    conn.close()
