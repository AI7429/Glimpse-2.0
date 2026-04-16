CREATE TABLE IF NOT EXISTS approval_request_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS approval_requests (
    id TEXT PRIMARY KEY,
    approval_no TEXT NOT NULL UNIQUE,
    request_type TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    action_payload TEXT NOT NULL,
    action_requested_by TEXT NOT NULL,
    action_requested_at TEXT NOT NULL,
    required_approvals INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_approval_requests_subject
    ON approval_requests(subject_type, subject_id, action_type, created_at);

CREATE INDEX IF NOT EXISTS idx_approval_requests_status
    ON approval_requests(status, created_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_approval_requests_active_gate
    ON approval_requests(request_type, subject_type, subject_id, action_type, action_payload)
    WHERE required_approvals > 0 AND status IN ('pending', 'approved');