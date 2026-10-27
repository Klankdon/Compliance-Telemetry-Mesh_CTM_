import os
import json
import sqlite3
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

def ensure_dynamic_table(db_path, table_name, schema_definition):
    """Dynamically creates a table if it doesn't already exist."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(f"CREATE TABLE IF NOT EXISTS {table_name} ({schema_definition});")
    conn.commit()
    conn.close()

def init_db():
    query = """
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
):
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
