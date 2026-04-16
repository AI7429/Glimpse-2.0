CREATE TABLE IF NOT EXISTS ceu_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS ceu_records (
    id TEXT PRIMARY KEY,
    ceu_no TEXT NOT NULL UNIQUE,
    hypothesis TEXT NOT NULL,
    parent_asset_ref TEXT NOT NULL,
    target_frontstage TEXT NOT NULL,
    platform_variants TEXT NOT NULL,
    relationship_summary TEXT NOT NULL,
    owner TEXT,
    created_by TEXT NOT NULL,
    status TEXT NOT NULL,
    responsible_party TEXT,
    missing_items TEXT NOT NULL DEFAULT '[]',
    review_due_at TEXT,
    governance_status TEXT,
    governance_priority TEXT,
    retry_blocked INTEGER NOT NULL DEFAULT 0,
    escalated_at TEXT,
    escalation_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_status_change_at TEXT NOT NULL,
    last_status_change_reason TEXT NOT NULL,
    last_status_changed_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_ceu_records_status ON ceu_records(status);
CREATE INDEX IF NOT EXISTS idx_ceu_records_review_due_at ON ceu_records(review_due_at);