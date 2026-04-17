ALTER TABLE critic_weight_versions
    ADD COLUMN status TEXT NOT NULL DEFAULT 'active';

UPDATE critic_weight_versions
SET status = CASE
    WHEN is_current = 1 THEN 'active'
    ELSE 'superseded'
END;

CREATE INDEX IF NOT EXISTS idx_critic_weight_versions_effective_month
    ON critic_weight_versions(effective_month, status);