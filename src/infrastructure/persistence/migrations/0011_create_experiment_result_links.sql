CREATE TABLE IF NOT EXISTS experiment_result_links (
    id TEXT PRIMARY KEY,
    experiment_no TEXT NOT NULL,
    entry_no TEXT NOT NULL,
    ledger_type TEXT NOT NULL,
    entry_source_type TEXT NOT NULL,
    entry_source_id TEXT NOT NULL,
    link_source TEXT NOT NULL,
    linked_by TEXT NOT NULL,
    linked_at TEXT NOT NULL,
    shared_group_ref TEXT,
    shared_attribution_status TEXT NOT NULL DEFAULT 'none',
    include_in_formal_aggregation INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (experiment_no) REFERENCES experiments(experiment_no),
    FOREIGN KEY (entry_no) REFERENCES ledger_entries(entry_no),
    UNIQUE (experiment_no, entry_no)
);

CREATE INDEX IF NOT EXISTS idx_experiment_result_links_experiment
    ON experiment_result_links(experiment_no, linked_at, entry_no);

CREATE INDEX IF NOT EXISTS idx_experiment_result_links_entry
    ON experiment_result_links(entry_no, linked_at, experiment_no);

CREATE INDEX IF NOT EXISTS idx_experiment_result_links_share_group
    ON experiment_result_links(shared_group_ref, experiment_no, entry_no);

CREATE TABLE IF NOT EXISTS shared_attribution_allocations (
    id TEXT PRIMARY KEY,
    share_group_ref TEXT NOT NULL,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    allocation_percentage REAL NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (share_group_ref, subject_type, subject_id)
);

CREATE INDEX IF NOT EXISTS idx_shared_attribution_allocations_group
    ON shared_attribution_allocations(share_group_ref, subject_type, subject_id);