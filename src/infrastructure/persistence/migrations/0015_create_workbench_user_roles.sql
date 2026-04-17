CREATE TABLE IF NOT EXISTS workbench_user_roles (
    user_id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    assigned_by TEXT NOT NULL,
    assigned_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workbench_user_roles_role
    ON workbench_user_roles(role, assigned_at, user_id);