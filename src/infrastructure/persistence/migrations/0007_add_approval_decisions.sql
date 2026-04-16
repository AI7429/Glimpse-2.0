ALTER TABLE approval_requests ADD COLUMN source_approval_no TEXT;

CREATE INDEX IF NOT EXISTS idx_approval_requests_source_approval
    ON approval_requests(source_approval_no, created_at);

CREATE TABLE IF NOT EXISTS approval_decisions (
    id TEXT PRIMARY KEY,
    approval_no TEXT NOT NULL,
    decision_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    comment TEXT,
    reason_code TEXT,
    source_request_no TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (approval_no) REFERENCES approval_requests(approval_no)
);

CREATE INDEX IF NOT EXISTS idx_approval_decisions_approval_no
    ON approval_decisions(approval_no, occurred_at, created_at);