CREATE TABLE IF NOT EXISTS circuit_breaker_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS circuit_breaker_records (
    id TEXT PRIMARY KEY,
    breaker_no TEXT NOT NULL UNIQUE,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    trigger_source TEXT NOT NULL,
    trigger_reason TEXT NOT NULL,
    severity TEXT NOT NULL,
    blocked_scope TEXT NOT NULL,
    rollback_level TEXT NOT NULL,
    recovery_requirements TEXT NOT NULL DEFAULT '[]',
    hit_rule_codes TEXT NOT NULL DEFAULT '[]',
    decision_basis TEXT NOT NULL DEFAULT '{}',
    resolution_status TEXT NOT NULL,
    triggered_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_circuit_breaker_records_lookup
    ON circuit_breaker_records(resolution_status, blocked_scope, subject_type, subject_id, triggered_at, breaker_no);

CREATE UNIQUE INDEX IF NOT EXISTS idx_circuit_breaker_active_unique
    ON circuit_breaker_records(subject_type, subject_id, blocked_scope)
    WHERE resolution_status = 'active';