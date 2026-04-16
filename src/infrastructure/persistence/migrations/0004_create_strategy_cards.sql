CREATE TABLE IF NOT EXISTS strategy_card_sequence (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);

CREATE TABLE IF NOT EXISTS strategy_cards (
    id TEXT PRIMARY KEY,
    card_no TEXT NOT NULL UNIQUE,
    track TEXT NOT NULL,
    platforms TEXT NOT NULL,
    frontstage_roles TEXT NOT NULL,
    content_format TEXT NOT NULL,
    revenue_path TEXT NOT NULL,
    known_risks TEXT NOT NULL,
    latest_result_evidence TEXT,
    status TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_transition_at TEXT NOT NULL,
    last_transition_reason TEXT NOT NULL,
    last_transition_basis TEXT,
    last_transition_by TEXT
);

CREATE TABLE IF NOT EXISTS strategy_transition_history (
    id TEXT PRIMARY KEY,
    card_no TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    reason TEXT NOT NULL,
    basis TEXT,
    changed_by TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    blocked INTEGER NOT NULL DEFAULT 0,
    blocking_reason TEXT,
    FOREIGN KEY (card_no) REFERENCES strategy_cards(card_no)
);

CREATE INDEX IF NOT EXISTS idx_strategy_cards_status ON strategy_cards(status);
CREATE INDEX IF NOT EXISTS idx_strategy_cards_last_transition_at ON strategy_cards(last_transition_at);
CREATE INDEX IF NOT EXISTS idx_strategy_transition_history_card_no_changed_at ON strategy_transition_history(card_no, changed_at);