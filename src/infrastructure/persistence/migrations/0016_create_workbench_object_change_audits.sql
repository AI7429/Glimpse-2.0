CREATE TABLE IF NOT EXISTS workbench_object_change_audit_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS workbench_object_change_audits (
    audit_no TEXT PRIMARY KEY,
    view_key TEXT NOT NULL,
    record_ref TEXT NOT NULL,
    action TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    reason TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    expected_updated_at TEXT,
    actual_updated_at TEXT,
    blocking_reason TEXT
);

CREATE INDEX IF NOT EXISTS idx_workbench_object_change_audits_subject
    ON workbench_object_change_audits(view_key, record_ref, changed_at, audit_no);