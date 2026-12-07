import os
import json
import psycopg2
from psycopg2.extras import RealDictCursor

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Database Connection Settings (set via environment or .env)
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "ctm_audit")
DB_USER = os.getenv("DB_USER", "ctm_admin")
DB_PASS = os.getenv("DB_PASS", "")


def get_db_connection():
    if not DB_PASS:
        raise ValueError("DB_PASS environment variable is not set.")
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASS,
        cursor_factory=RealDictCursor,
    )


def init_db():
    """Initializes both primary audit logs and shadow/staging evaluation tables."""
    query = """
    -- Primary Audit Table
    CREATE TABLE IF NOT EXISTS audit_logs (
        id SERIAL PRIMARY KEY,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        subject_id TEXT,
        actor_id TEXT,
        is_ai BOOLEAN,
        ai_probability FLOAT,
        suspected_source VARCHAR(50),
        reasons JSONB,
        raw_content TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_is_ai ON audit_logs(is_ai);
    CREATE INDEX IF NOT EXISTS idx_actor_id ON audit_logs(actor_id);

    -- Shadow / Staging Evaluation Table
    CREATE TABLE IF NOT EXISTS audit_logs_staging (
        id SERIAL PRIMARY KEY,
        timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        audit_log_id INT REFERENCES audit_logs(id) ON DELETE CASCADE,
        subject_id TEXT,
        actor_id TEXT,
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
    subject_id: str,
    actor_id: str,
    raw_content: str,
    is_ai: bool,
    ai_probability: float,
    suspected_source: str,
    reasons: list,
) -> int:
    """Saves a primary audit record and returns its generated ID."""
    query = """
    INSERT INTO audit_logs (subject_id, actor_id, raw_content, is_ai, ai_probability, suspected_source, reasons)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
    RETURNING id;
    """
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute(
            query,
            (
                subject_id,
                actor_id,
                raw_content,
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
    subject_id: str,
    actor_id: str,
    staging_is_ai: bool,
    staging_ai_probability: float,
    live_ai_probability: float,
    suspected_source: str,
    reasons: list,
    run_status: str = "SUCCESS",
    error_message: str = None,
):
    """Saves a parallel shadow audit result generated during a benchmark/evaluation run."""
    score_delta = (
        round(abs(staging_ai_probability - live_ai_probability), 4)
        if staging_ai_probability is not None
        else 0.0
    )

    query = """
    INSERT INTO audit_logs_staging (
        audit_log_id, subject_id, actor_id, staging_is_ai,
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
                subject_id,
                actor_id,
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
