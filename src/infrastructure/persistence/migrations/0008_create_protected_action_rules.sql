CREATE TABLE IF NOT EXISTS protected_action_rules (
    id TEXT PRIMARY KEY,
    action_type TEXT NOT NULL UNIQUE,
    protection_level TEXT NOT NULL,
    block_mode TEXT NOT NULL,
    extra_approval_required INTEGER NOT NULL DEFAULT 0,
    double_confirm_required INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    updated_reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_protected_action_rules_status
    ON protected_action_rules(status, action_type);

CREATE TABLE IF NOT EXISTS protected_action_audit_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS protected_action_audits (
    id TEXT PRIMARY KEY,
    audit_no TEXT NOT NULL UNIQUE,
    action_type TEXT NOT NULL,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    confirmer TEXT,
    event_type TEXT NOT NULL,
    reason TEXT NOT NULL,
    protection_level TEXT NOT NULL,
    block_mode TEXT,
    approval_no TEXT,
    action_payload TEXT NOT NULL DEFAULT '{}',
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (approval_no) REFERENCES approval_requests(approval_no)
);

CREATE INDEX IF NOT EXISTS idx_protected_action_audits_lookup
    ON protected_action_audits(action_type, subject_type, subject_id, created_at, audit_no);

INSERT OR IGNORE INTO protected_action_rules (
    id,
    action_type,
    protection_level,
    block_mode,
    extra_approval_required,
    double_confirm_required,
    status,
    updated_reason,
    created_at,
    updated_at
) VALUES
    ('par-0001', 'modify-hard-boundary', 'hard', 'forbid', 0, 0, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00'),
    ('par-0002', 'disable-kill-switch', 'hard', 'forbid', 0, 0, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00'),
    ('par-0003', 'delete-risk-ledger-entry', 'hard', 'forbid', 0, 0, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00'),
    ('par-0004', 'overwrite-primary-strategy-archive', 'hard', 'forbid', 0, 0, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00'),
    ('par-0005', 'bypass-approval-high-risk-experiment', 'hard', 'forbid', 0, 0, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00'),
    ('par-0006', 'execute-high-risk-recovery', 'governed', 'governance-review', 1, 1, 'active', 'default protected action seed', '2026-04-16T00:00:00+00:00', '2026-04-16T00:00:00+00:00');