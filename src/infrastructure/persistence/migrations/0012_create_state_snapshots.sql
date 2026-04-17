CREATE TABLE IF NOT EXISTS state_snapshot_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS state_snapshots (
    id TEXT PRIMARY KEY,
    snapshot_no TEXT NOT NULL UNIQUE,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    platform_role_state TEXT NOT NULL,
    track_maturity TEXT NOT NULL,
    pattern_effectiveness TEXT NOT NULL,
    risk_health TEXT NOT NULL,
    frontstage_priority TEXT NOT NULL,
    input_summary TEXT NOT NULL,
    evidence_complete INTEGER NOT NULL DEFAULT 1,
    incomplete_reason TEXT,
    missing_sources TEXT NOT NULL,
    include_in_formal_decision INTEGER NOT NULL DEFAULT 1,
    generated_at TEXT NOT NULL,
    generated_by TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_state_snapshots_subject_window
    ON state_snapshots(subject_type, subject_id, window_start, window_end, generated_at, snapshot_no);
