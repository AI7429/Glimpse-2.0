from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from src.domain.workbench.models import (
    WorkbenchObjectChangeAudit,
    WorkbenchRole,
    WorkbenchUserRoleAssignment,
    WorkbenchViewKey,
)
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

    def create_object_change_audit(
        self,
        *,
        view_key: WorkbenchViewKey | str,
        record_ref: str,
        action: str,
        changed_by: str,
        reason: str,
        outcome: str,
        changed_at: datetime | None = None,
        expected_updated_at: datetime | None = None,
        actual_updated_at: datetime | None = None,
        blocking_reason: str | None = None,
    ) -> WorkbenchObjectChangeAudit:
        when = changed_at or _utc_now()
        cursor = self.connection.cursor()
        cursor.execute("INSERT INTO workbench_object_change_audit_sequence DEFAULT VALUES")
        sequence_id = cursor.lastrowid
        audit_no = f"WBA-{sequence_id:04d}"
        normalized_view_key = _view_key(view_key)
        self.connection.execute(
            """
            INSERT INTO workbench_object_change_audits (
                audit_no,
                view_key,
                record_ref,
                action,
                changed_by,
                reason,
                changed_at,
                outcome,
                expected_updated_at,
                actual_updated_at,
                blocking_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_no,
                normalized_view_key.value,
                record_ref,
                action,
                changed_by,
                reason,
                _to_iso(when),
                outcome,
                _to_iso(expected_updated_at) if expected_updated_at is not None else None,
                _to_iso(actual_updated_at) if actual_updated_at is not None else None,
                blocking_reason,
            ),
        )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT * FROM workbench_object_change_audits WHERE audit_no = ?",
            (audit_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"workbench audit not found: {audit_no}")
        return _row_to_object_change_audit(row)

    def list_object_change_audits(
        self,
        *,
        view_key: WorkbenchViewKey | str,
        record_ref: str,
    ) -> list[WorkbenchObjectChangeAudit]:
        rows = self.connection.execute(
            """
            SELECT * FROM workbench_object_change_audits
            WHERE view_key = ? AND record_ref = ?
            ORDER BY changed_at ASC, audit_no ASC
            """,
            (_view_key(view_key).value, record_ref),
        ).fetchall()
        return [_row_to_object_change_audit(row) for row in rows]


def _role(value: WorkbenchRole | str) -> WorkbenchRole:
    if isinstance(value, WorkbenchRole):
        return value
    return WorkbenchRole(str(value).strip())


def _view_key(value: WorkbenchViewKey | str) -> WorkbenchViewKey:
    if isinstance(value, WorkbenchViewKey):
        return value
    return WorkbenchViewKey(str(value).strip())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _row_to_object_change_audit(row: sqlite3.Row) -> WorkbenchObjectChangeAudit:
    return WorkbenchObjectChangeAudit(
        audit_no=row["audit_no"],
        view_key=WorkbenchViewKey(row["view_key"]),
        record_ref=row["record_ref"],
        action=row["action"],
        changed_by=row["changed_by"],
        reason=row["reason"],
        changed_at=_from_iso(row["changed_at"]),
        outcome=row["outcome"],
        expected_updated_at=_from_iso(row["expected_updated_at"]) if row["expected_updated_at"] else None,
        actual_updated_at=_from_iso(row["actual_updated_at"]) if row["actual_updated_at"] else None,
        blocking_reason=row["blocking_reason"],
    )