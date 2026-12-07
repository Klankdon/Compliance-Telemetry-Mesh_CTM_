CREATE TABLE IF NOT EXISTS ai_violations (
    id SERIAL PRIMARY KEY,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    device_id TEXT NOT NULL,
    device_name TEXT,
    site_location TEXT,
    attempted_target TEXT NOT NULL,
    http_status_code INT DEFAULT 403,
    attempt_count_24h INT DEFAULT 1,
    rule_id TEXT,
    severity VARCHAR(20) DEFAULT 'medium',
    deterministic_match BOOLEAN DEFAULT FALSE,
    secondary_score FLOAT,
    validator_verdict TEXT,
    containment_action VARCHAR(50) DEFAULT 'logged',
    metadata JSONB
);

CREATE INDEX IF NOT EXISTS idx_ai_violations_device ON ai_violations(device_id);
CREATE INDEX IF NOT EXISTS idx_ai_violations_time ON ai_violations(timestamp);
CREATE INDEX IF NOT EXISTS idx_ai_violations_severity ON ai_violations(severity);
