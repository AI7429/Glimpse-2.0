CREATE TABLE IF NOT EXISTS experiment_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    experiment_no TEXT NOT NULL UNIQUE,
    hypothesis TEXT NOT NULL,
    ceu_ref TEXT NOT NULL,
    strategy_card_ref TEXT NOT NULL,
    window_start TEXT NOT NULL,
    window_end TEXT NOT NULL,
    budget_limit REAL NOT NULL,
    success_criteria TEXT NOT NULL,
    failure_criteria TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    approval_required INTEGER NOT NULL DEFAULT 0,
    execution_result TEXT,
    critic_conclusion TEXT,
    data_insufficient INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_transition_at TEXT NOT NULL,
    last_transition_reason TEXT NOT NULL,
    last_transition_by TEXT,
    terminal_reason TEXT,
    terminal_at TEXT,
    terminal_by TEXT
);

CREATE INDEX IF NOT EXISTS idx_experiments_status
    ON experiments(status, risk_level, experiment_no);

CREATE TABLE IF NOT EXISTS experiment_transition_history (
    id TEXT PRIMARY KEY,
    experiment_no TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    reason TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    blocked INTEGER NOT NULL,
    blocking_reason TEXT,
    approval_ref TEXT,
    audit_ref TEXT,
    metadata TEXT NOT NULL,
    FOREIGN KEY (experiment_no) REFERENCES experiments(experiment_no)
);

CREATE INDEX IF NOT EXISTS idx_experiment_transition_history_experiment
    ON experiment_transition_history(experiment_no, changed_at, id);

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
    ('par-0007', 'start-high-risk-experiment', 'governed', 'governance-review', 1, 1, 'active', 'default protected action seed', '2026-04-17T00:00:00+00:00', '2026-04-17T00:00:00+00:00'),
    ('par-0008', 'stop-high-risk-experiment', 'governed', 'governance-review', 1, 1, 'active', 'default protected action seed', '2026-04-17T00:00:00+00:00', '2026-04-17T00:00:00+00:00'),
    ('par-0009', 'rollback-high-risk-experiment', 'governed', 'governance-review', 1, 1, 'active', 'default protected action seed', '2026-04-17T00:00:00+00:00', '2026-04-17T00:00:00+00:00');