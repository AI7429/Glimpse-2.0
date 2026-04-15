ALTER TABLE ledger_entries ADD COLUMN source_metadata TEXT NOT NULL DEFAULT '{}';

ALTER TABLE ledger_entries ADD COLUMN duplicate_status TEXT NOT NULL DEFAULT 'normal'
    CHECK (duplicate_status IN ('normal', 'duplicate-retained', 'manual-note'));

ALTER TABLE ledger_entries ADD COLUMN include_in_aggregation INTEGER NOT NULL DEFAULT 1
    CHECK (include_in_aggregation IN (0, 1));

ALTER TABLE ledger_entries ADD COLUMN duplicate_group_id TEXT;

ALTER TABLE ledger_entries ADD COLUMN duplicate_note TEXT;

ALTER TABLE ledger_entries ADD COLUMN duplicate_signature TEXT;

ALTER TABLE ledger_entries ADD COLUMN idempotency_key TEXT;

CREATE INDEX IF NOT EXISTS idx_ledger_entries_duplicate_signature
    ON ledger_entries (ledger_type, source_type, duplicate_signature, include_in_aggregation);

CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_entries_idempotency_key
    ON ledger_entries (idempotency_key)
    WHERE idempotency_key IS NOT NULL;