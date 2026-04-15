CREATE TABLE IF NOT EXISTS ledger_entry_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    id TEXT PRIMARY KEY,
    entry_no TEXT NOT NULL UNIQUE,
    ledger_type TEXT NOT NULL CHECK (ledger_type IN ('market', 'execution', 'risk', 'operating')),
    occurred_at TEXT NOT NULL CHECK (trim(occurred_at) <> ''),
    source_type TEXT NOT NULL CHECK (source_type IN ('manual', 'adapter')),
    source_id TEXT NOT NULL CHECK (trim(source_id) <> ''),
    payload TEXT NOT NULL,
    created_by TEXT NOT NULL CHECK (trim(created_by) <> ''),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ledger_entries_source_id
    ON ledger_entries (source_id, occurred_at);

CREATE INDEX IF NOT EXISTS idx_ledger_entries_occurred_at
    ON ledger_entries (occurred_at);

CREATE TRIGGER IF NOT EXISTS prevent_ledger_audit_field_updates
BEFORE UPDATE OF occurred_at, source_type, source_id, created_by ON ledger_entries
BEGIN
    SELECT RAISE(ABORT, 'immutable audit fields cannot be updated');
END;