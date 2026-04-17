from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from src.domain.workbench.models import WorkbenchRole, WorkbenchUserRoleAssignment
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class WorkbenchRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        LedgerRepository(self.connection).initialize_schema()

    def assign_role(
        self,
        *,
        user_id: str,
        role: WorkbenchRole | str,
        assigned_by: str,
        assigned_at: datetime | None = None,
    ) -> WorkbenchUserRoleAssignment:
        normalized_role = _role(role)
        when = assigned_at or _utc_now()
        self.connection.execute(
            """
            INSERT INTO workbench_user_roles (user_id, role, assigned_by, assigned_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                role = excluded.role,
                assigned_by = excluded.assigned_by,
                assigned_at = excluded.assigned_at,
                updated_at = excluded.updated_at
            """,
            (user_id, normalized_role.value, assigned_by, _to_iso(when), _to_iso(when)),
        )
        self.connection.commit()
        return self.get_role_assignment(user_id)

    def get_role_assignment(self, user_id: str) -> WorkbenchUserRoleAssignment:
        row = self.connection.execute(
            "SELECT * FROM workbench_user_roles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"workbench user role not found: {user_id}")
        return WorkbenchUserRoleAssignment(
            user_id=row["user_id"],
            role=WorkbenchRole(row["role"]),
            assigned_by=row["assigned_by"],
            assigned_at=_from_iso(row["assigned_at"]),
        )

    def list_role_assignments(self) -> list[WorkbenchUserRoleAssignment]:
        rows = self.connection.execute(
            "SELECT * FROM workbench_user_roles ORDER BY assigned_at ASC, user_id ASC"
        ).fetchall()
        return [
            WorkbenchUserRoleAssignment(
                user_id=row["user_id"],
                role=WorkbenchRole(row["role"]),
                assigned_by=row["assigned_by"],
                assigned_at=_from_iso(row["assigned_at"]),
            )
            for row in rows
        ]


def _role(value: WorkbenchRole | str) -> WorkbenchRole:
    if isinstance(value, WorkbenchRole):
        return value
    return WorkbenchRole(str(value).strip())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)