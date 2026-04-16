CREATE TABLE IF NOT EXISTS ceu_strategy_associations (
    id TEXT PRIMARY KEY,
    ceu_no TEXT NOT NULL,
    strategy_card_no TEXT NOT NULL,
    associated_by TEXT NOT NULL,
    associated_at TEXT NOT NULL,
    association_reason TEXT NOT NULL,
    UNIQUE (ceu_no, strategy_card_no),
    FOREIGN KEY (ceu_no) REFERENCES ceu_records(ceu_no),
    FOREIGN KEY (strategy_card_no) REFERENCES strategy_cards(card_no)
);

CREATE INDEX IF NOT EXISTS idx_ceu_strategy_associations_ceu_no
    ON ceu_strategy_associations(ceu_no, associated_at);

CREATE INDEX IF NOT EXISTS idx_ceu_strategy_associations_strategy_card_no
    ON ceu_strategy_associations(strategy_card_no, associated_at);