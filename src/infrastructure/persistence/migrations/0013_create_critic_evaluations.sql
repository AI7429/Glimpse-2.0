CREATE TABLE IF NOT EXISTS critic_weight_versions (
    id TEXT PRIMARY KEY,
    version_no TEXT NOT NULL UNIQUE,
    effective_month TEXT NOT NULL,
    weight_payload TEXT NOT NULL,
    change_reason TEXT NOT NULL,
    expected_impact TEXT NOT NULL,
    review_due_at TEXT NOT NULL,
    approval_request_ref TEXT,
    rolled_back_from_ref TEXT,
    is_current INTEGER NOT NULL DEFAULT 0
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_critic_weight_versions_current
    ON critic_weight_versions(is_current)
    WHERE is_current = 1;

INSERT OR IGNORE INTO critic_weight_versions (
    id,
    version_no,
    effective_month,
    weight_payload,
    change_reason,
    expected_impact,
    review_due_at,
    approval_request_ref,
    rolled_back_from_ref,
    is_current
) VALUES (
    'critic-weight-version-0001',
    'WGT-0001',
    '2026-04',
    '{"asset_compounding": 0.2, "human_effort": 0.2, "revenue_contribution": 0.2, "risk_loss": 0.2, "transferability": 0.2}',
    'default critic baseline for story 4.4',
    'stabilize experiment-scope critic scoring before governance rollout',
    '2026-05-01T00:00:00+00:00',
    NULL,
    NULL,
    1
);

CREATE TABLE IF NOT EXISTS critic_evaluation_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS critic_evaluations (
    id TEXT PRIMARY KEY,
    evaluation_no TEXT NOT NULL UNIQUE,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    snapshot_ref TEXT,
    weight_version_no TEXT NOT NULL,
    dimension_scores TEXT NOT NULL,
    total_score REAL,
    recommendation TEXT,
    evidence_status TEXT NOT NULL,
    blocking_reason TEXT,
    allow_formal_recommendation INTEGER NOT NULL DEFAULT 0,
    evidence_summary TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    generated_by TEXT NOT NULL,
    FOREIGN KEY (weight_version_no) REFERENCES critic_weight_versions(version_no),
    FOREIGN KEY (snapshot_ref) REFERENCES state_snapshots(snapshot_no)
);

CREATE INDEX IF NOT EXISTS idx_critic_evaluations_subject_window
    ON critic_evaluations(subject_type, subject_id, window_start, window_end, generated_at, evaluation_no);
