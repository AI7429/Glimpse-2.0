from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from src.domain.control.models import (
    CircuitBreakerRecord,
    CircuitBreakerRecordDraft,
    CircuitBreakerResolutionStatus,
    CircuitBreakerRollbackLevel,
    CircuitBreakerScope,
    CircuitBreakerSeverity,
    ProtectedActionAudit,
    ProtectedActionAuditDraft,
    ProtectedActionAuditEvent,
    ProtectedActionBlockMode,
    ProtectedActionDetail,
    ProtectedActionRule,
    ProtectedActionRuleStatus,
    ProtectionLevel,
)
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository


class ProtectedActionRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        ApprovalRequestRepository(self.connection).initialize_schema()

    def get_active_rule(self, action_type: str) -> ProtectedActionRule | None:
        row = self.connection.execute(
            """
            SELECT * FROM protected_action_rules
            WHERE action_type = ? AND status = 'active'
            LIMIT 1
            """,
            (action_type,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_rule(row)

    def list_active_rules(self) -> list[ProtectedActionRule]:
        rows = self.connection.execute(
            "SELECT * FROM protected_action_rules WHERE status = 'active' ORDER BY action_type ASC"
        ).fetchall()
        return [_row_to_rule(row) for row in rows]

    def record_audit(self, draft: ProtectedActionAuditDraft) -> ProtectedActionAudit:
        now = _utc_now()
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("INSERT INTO protected_action_audit_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            audit_no = f"PAA-{sequence_id:04d}"
            audit = ProtectedActionAudit(
                id=str(uuid.uuid4()),
                audit_no=audit_no,
                action_type=draft.action_type,
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                actor=draft.actor,
                confirmer=draft.confirmer,
                event_type=draft.event_type,
                reason=draft.reason,
                protection_level=draft.protection_level,
                block_mode=draft.block_mode,
                approval_no=draft.approval_no,
                action_payload=draft.action_payload,
                metadata=draft.metadata,
                created_at=now,
            )
            cursor.execute(
                """
                INSERT INTO protected_action_audits (
                    id,
                    audit_no,
                    action_type,
                    subject_type,
                    subject_id,
                    actor,
                    confirmer,
                    event_type,
                    reason,
                    protection_level,
                    block_mode,
                    approval_no,
                    action_payload,
                    metadata,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit.id,
                    audit.audit_no,
                    audit.action_type,
                    audit.subject_type,
                    audit.subject_id,
                    audit.actor,
                    audit.confirmer,
                    audit.event_type.value,
                    audit.reason,
                    audit.protection_level.value,
                    audit.block_mode.value if audit.block_mode is not None else None,
                    audit.approval_no,
                    json.dumps(audit.action_payload, sort_keys=True),
                    json.dumps(audit.metadata, sort_keys=True),
                    _to_iso(audit.created_at),
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return audit

    def list_audits(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
    ) -> list[ProtectedActionAudit]:
        rows = self.connection.execute(
            """
            SELECT * FROM protected_action_audits
            WHERE action_type = ? AND subject_type = ? AND subject_id = ?
            ORDER BY created_at ASC, audit_no ASC
            """,
            (action_type, subject_type, subject_id),
        ).fetchall()
        return [_row_to_audit(row) for row in rows]

    def get_action_detail(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
    ) -> ProtectedActionDetail:
        return ProtectedActionDetail(
            rule=self.get_active_rule(action_type),
            audits=tuple(
                self.list_audits(
                    action_type=action_type,
                    subject_type=subject_type,
                    subject_id=subject_id,
                )
            ),
        )


class CircuitBreakerRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        ApprovalRequestRepository(self.connection).initialize_schema()

    def create_record(self, draft: CircuitBreakerRecordDraft) -> CircuitBreakerRecord:
        triggered_at = draft.triggered_at or _utc_now()
        record = CircuitBreakerRecord(
            id=str(uuid.uuid4()),
            breaker_no="",
            subject_type=draft.subject_type,
            subject_id=draft.subject_id,
            trigger_source=draft.trigger_source,
            trigger_reason=draft.trigger_reason,
            severity=draft.severity,
            blocked_scope=draft.blocked_scope,
            rollback_level=draft.rollback_level,
            recovery_requirements=draft.recovery_requirements,
            hit_rule_codes=draft.hit_rule_codes,
            decision_basis=draft.decision_basis,
            resolution_status=draft.resolution_status,
            triggered_at=triggered_at,
            resolved_at=draft.resolved_at,
        )
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("INSERT INTO circuit_breaker_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            record = CircuitBreakerRecord(
                id=record.id,
                breaker_no=f"CBR-{sequence_id:04d}",
                subject_type=record.subject_type,
                subject_id=record.subject_id,
                trigger_source=record.trigger_source,
                trigger_reason=record.trigger_reason,
                severity=record.severity,
                blocked_scope=record.blocked_scope,
                rollback_level=record.rollback_level,
                recovery_requirements=record.recovery_requirements,
                hit_rule_codes=record.hit_rule_codes,
                decision_basis=record.decision_basis,
                resolution_status=record.resolution_status,
                triggered_at=record.triggered_at,
                resolved_at=record.resolved_at,
            )
            cursor.execute(
                """
                INSERT INTO circuit_breaker_records (
                    id,
                    breaker_no,
                    subject_type,
                    subject_id,
                    trigger_source,
                    trigger_reason,
                    severity,
                    blocked_scope,
                    rollback_level,
                    recovery_requirements,
                    hit_rule_codes,
                    decision_basis,
                    resolution_status,
                    triggered_at,
                    resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.breaker_no,
                    record.subject_type,
                    record.subject_id,
                    record.trigger_source,
                    record.trigger_reason,
                    record.severity.value,
                    record.blocked_scope.value,
                    record.rollback_level.value,
                    json.dumps(record.recovery_requirements),
                    json.dumps(record.hit_rule_codes),
                    json.dumps(record.decision_basis, sort_keys=True),
                    record.resolution_status.value,
                    _to_iso(record.triggered_at),
                    _to_iso(record.resolved_at) if record.resolved_at is not None else None,
                ),
            )
            self.connection.commit()
        except sqlite3.IntegrityError:
            self.connection.rollback()
            existing = self._get_active_record(
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                blocked_scope=draft.blocked_scope,
            )
            if existing is not None:
                return existing
            raise
        except Exception:
            self.connection.rollback()
            raise
        return record

    def list_records(
        self,
        *,
        resolution_status: CircuitBreakerResolutionStatus | None = None,
        blocked_scope: CircuitBreakerScope | None = None,
        subject_type: str | None = None,
        subject_id: str | None = None,
    ) -> list[CircuitBreakerRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if resolution_status is not None:
            clauses.append("resolution_status = ?")
            params.append(resolution_status.value)
        if blocked_scope is not None:
            clauses.append("blocked_scope = ?")
            params.append(blocked_scope.value)
        if subject_type is not None:
            clauses.append("subject_type = ?")
            params.append(subject_type)
        if subject_id is not None:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.connection.execute(
            f"""
            SELECT * FROM circuit_breaker_records
            {where}
            ORDER BY triggered_at DESC, breaker_no DESC
            """,
            tuple(params),
        ).fetchall()
        return [_row_to_circuit_breaker_record(row) for row in rows]

    def get_latest_record(self, *, subject_type: str, subject_id: str) -> CircuitBreakerRecord | None:
        row = self.connection.execute(
            """
            SELECT * FROM circuit_breaker_records
            WHERE subject_type = ? AND subject_id = ?
            ORDER BY triggered_at DESC, breaker_no DESC
            LIMIT 1
            """,
            (subject_type, subject_id),
        ).fetchone()
        if row is None:
            return None
        return _row_to_circuit_breaker_record(row)

    def _get_active_record(
        self,
        *,
        subject_type: str,
        subject_id: str,
        blocked_scope: CircuitBreakerScope,
    ) -> CircuitBreakerRecord | None:
        row = self.connection.execute(
            """
            SELECT * FROM circuit_breaker_records
            WHERE subject_type = ? AND subject_id = ? AND blocked_scope = ? AND resolution_status = 'active'
            LIMIT 1
            """,
            (subject_type, subject_id, blocked_scope.value),
        ).fetchone()
        if row is None:
            return None
        return _row_to_circuit_breaker_record(row)


def _row_to_rule(row: sqlite3.Row) -> ProtectedActionRule:
    return ProtectedActionRule(
        id=row["id"],
        action_type=row["action_type"],
        protection_level=ProtectionLevel(row["protection_level"]),
        block_mode=ProtectedActionBlockMode(row["block_mode"]),
        extra_approval_required=bool(row["extra_approval_required"]),
        double_confirm_required=bool(row["double_confirm_required"]),
        status=ProtectedActionRuleStatus(row["status"]),
        updated_reason=row["updated_reason"],
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
    )


def _row_to_audit(row: sqlite3.Row) -> ProtectedActionAudit:
    block_mode = row["block_mode"]
    return ProtectedActionAudit(
        id=row["id"],
        audit_no=row["audit_no"],
        action_type=row["action_type"],
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        actor=row["actor"],
        confirmer=row["confirmer"],
        event_type=ProtectedActionAuditEvent(row["event_type"]),
        reason=row["reason"],
        protection_level=ProtectionLevel(row["protection_level"]),
        block_mode=ProtectedActionBlockMode(block_mode) if block_mode is not None else None,
        approval_no=row["approval_no"],
        action_payload=json.loads(row["action_payload"]),
        metadata=json.loads(row["metadata"]),
        created_at=_from_iso(row["created_at"]),
    )


def _row_to_circuit_breaker_record(row: sqlite3.Row) -> CircuitBreakerRecord:
    return CircuitBreakerRecord(
        id=row["id"],
        breaker_no=row["breaker_no"],
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        trigger_source=row["trigger_source"],
        trigger_reason=row["trigger_reason"],
        severity=CircuitBreakerSeverity(row["severity"]),
        blocked_scope=CircuitBreakerScope(row["blocked_scope"]),
        rollback_level=CircuitBreakerRollbackLevel(row["rollback_level"]),
        recovery_requirements=tuple(json.loads(row["recovery_requirements"])),
        hit_rule_codes=tuple(json.loads(row["hit_rule_codes"])),
        decision_basis=json.loads(row["decision_basis"]),
        resolution_status=CircuitBreakerResolutionStatus(row["resolution_status"]),
        triggered_at=_from_iso(row["triggered_at"]),
        resolved_at=_from_iso(row["resolved_at"]) if row["resolved_at"] is not None else None,
    )


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
