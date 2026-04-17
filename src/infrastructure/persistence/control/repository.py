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
    RecoveryFreezeRecord,
    RecoveryFreezeRecordDraft,
    RecoveryFreezeStatus,
    RecoveryUnlockTargetState,
    ProtectedActionAudit,
    ProtectedActionAuditDraft,
    ProtectedActionAuditEvent,
    ProtectedActionBlockMode,
    ProtectedActionDetail,
    ProtectedActionRule,
    ProtectedActionRuleStatus,
    ProtectionLevel,
    RollbackExecutionStatus,
    RollbackRecord,
    RollbackRecordDraft,
    RollbackValidationStatus,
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
    _SEVERITY_RANK = {
        CircuitBreakerSeverity.MEDIUM: 1,
        CircuitBreakerSeverity.HIGH: 2,
        CircuitBreakerSeverity.CRITICAL: 3,
    }
    _RULE_PRIORITY = {
        "insufficient-evidence": 0,
        "major-risk-events": 1,
        "repeated-experiment-failures": 2,
        "net-profit-deterioration": 3,
        "manual-hours-over-budget": 4,
    }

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
            existing = self._get_active_record(
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                blocked_scope=draft.blocked_scope,
                connection=cursor,
            )
            if existing is not None:
                if not self._should_replace_active(existing, record):
                    self.connection.commit()
                    return existing
                updated = CircuitBreakerRecord(
                    id=existing.id,
                    breaker_no=existing.breaker_no,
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
                    UPDATE circuit_breaker_records
                    SET trigger_source = ?,
                        trigger_reason = ?,
                        severity = ?,
                        rollback_level = ?,
                        recovery_requirements = ?,
                        hit_rule_codes = ?,
                        decision_basis = ?,
                        resolution_status = ?,
                        triggered_at = ?,
                        resolved_at = ?
                    WHERE id = ?
                    """,
                    (
                        updated.trigger_source,
                        updated.trigger_reason,
                        updated.severity.value,
                        updated.rollback_level.value,
                        json.dumps(updated.recovery_requirements),
                        json.dumps(updated.hit_rule_codes),
                        json.dumps(updated.decision_basis, sort_keys=True),
                        updated.resolution_status.value,
                        _to_iso(updated.triggered_at),
                        _to_iso(updated.resolved_at) if updated.resolved_at is not None else None,
                        updated.id,
                    ),
                )
                self.connection.commit()
                return updated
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
        connection: sqlite3.Connection | sqlite3.Cursor | None = None,
    ) -> CircuitBreakerRecord | None:
        executor = connection or self.connection
        row = executor.execute(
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

    def _should_replace_active(
        self,
        existing: CircuitBreakerRecord,
        incoming: CircuitBreakerRecord,
    ) -> bool:
        existing_rank = self._decision_rank(existing)
        incoming_rank = self._decision_rank(incoming)
        if incoming_rank > existing_rank:
            return True
        if incoming_rank < existing_rank:
            return False
        return incoming.triggered_at >= existing.triggered_at and (
            incoming.hit_rule_codes != existing.hit_rule_codes
            or incoming.decision_basis != existing.decision_basis
            or incoming.trigger_reason != existing.trigger_reason
        )

    def _decision_rank(self, record: CircuitBreakerRecord) -> tuple[int, int]:
        selected_rule_code = record.decision_basis.get("selected_rule_code")
        return (
            self._SEVERITY_RANK[record.severity],
            -self._RULE_PRIORITY.get(selected_rule_code, 999),
        )

    def get_record_by_breaker_ref(self, breaker_ref: str) -> CircuitBreakerRecord | None:
        row = self.connection.execute(
            "SELECT * FROM circuit_breaker_records WHERE breaker_no = ? LIMIT 1",
            (breaker_ref,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_circuit_breaker_record(row)


class ControlRecoveryRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        ApprovalRequestRepository(self.connection).initialize_schema()
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS rollback_record_sequence (id INTEGER PRIMARY KEY AUTOINCREMENT)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS recovery_freeze_sequence (id INTEGER PRIMARY KEY AUTOINCREMENT)"
        )
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rollback_records (
                id TEXT PRIMARY KEY,
                rollback_no TEXT NOT NULL UNIQUE,
                breaker_ref TEXT NOT NULL,
                subject_type TEXT NOT NULL,
                subject_id TEXT NOT NULL,
                rollback_level TEXT NOT NULL,
                target_state_or_version TEXT NOT NULL,
                requested_by TEXT NOT NULL,
                requested_at TEXT NOT NULL,
                executed_by TEXT NOT NULL,
                executed_at TEXT NOT NULL,
                reason TEXT NOT NULL,
                execution_status TEXT NOT NULL,
                validation_status TEXT NOT NULL,
                validation_result TEXT NOT NULL,
                recovery_requirements TEXT NOT NULL,
                decision_basis TEXT NOT NULL,
                failure_reason TEXT
            )
            """
        )
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS recovery_freeze_records (
                id TEXT PRIMARY KEY,
                freeze_no TEXT NOT NULL UNIQUE,
                breaker_ref TEXT NOT NULL,
                rollback_ref TEXT NOT NULL,
                subject_type TEXT NOT NULL,
                subject_id TEXT NOT NULL,
                freeze_reason TEXT NOT NULL,
                status TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                released_by TEXT,
                released_at TEXT,
                manual_conclusion TEXT,
                responsibility_owner TEXT,
                unlock_evidence TEXT,
                unlock_target_state TEXT,
                governance_audit_ref TEXT,
                approval_ref TEXT
            )
            """
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_rollback_records_subject ON rollback_records(subject_type, subject_id, executed_at DESC, rollback_no DESC)"
        )
        self.connection.execute("DROP INDEX IF EXISTS idx_recovery_freeze_active")
        self.connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_recovery_freeze_active
            ON recovery_freeze_records(subject_type, subject_id)
            WHERE status = 'active'
            """
        )
        self.connection.commit()

    def build_rollback_record_draft(
        self,
        *,
        breaker_ref: str,
        subject_type: str,
        subject_id: str,
        rollback_level: CircuitBreakerRollbackLevel,
        target_state_or_version: str,
        requested_by: str,
        requested_at: datetime,
        executed_by: str,
        executed_at: datetime,
        reason: str,
        execution_status: RollbackExecutionStatus | str,
        validation_status: RollbackValidationStatus | str,
        validation_result: str,
        recovery_requirements: tuple[str, ...],
        decision_basis: dict[str, object],
        failure_reason: str | None,
    ) -> RollbackRecordDraft:
        return RollbackRecordDraft(
            breaker_ref=breaker_ref,
            subject_type=subject_type,
            subject_id=subject_id,
            rollback_level=rollback_level,
            target_state_or_version=target_state_or_version,
            requested_by=requested_by,
            requested_at=requested_at,
            executed_by=executed_by,
            executed_at=executed_at,
            reason=reason,
            execution_status=_rollback_execution_status(execution_status),
            validation_status=_rollback_validation_status(validation_status),
            validation_result=validation_result,
            recovery_requirements=recovery_requirements,
            decision_basis=dict(decision_basis),
            failure_reason=failure_reason,
        )

    def build_freeze_record_draft(
        self,
        *,
        breaker_ref: str,
        rollback_ref: str,
        subject_type: str,
        subject_id: str,
        freeze_reason: str,
        created_by: str,
        created_at: datetime,
    ) -> RecoveryFreezeRecordDraft:
        return RecoveryFreezeRecordDraft(
            breaker_ref=breaker_ref,
            rollback_ref=rollback_ref,
            subject_type=subject_type,
            subject_id=subject_id,
            freeze_reason=freeze_reason,
            created_by=created_by,
            created_at=created_at,
        )

    def create_rollback_record(self, draft: RollbackRecordDraft) -> RollbackRecord:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("INSERT INTO rollback_record_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            record = RollbackRecord(
                id=str(uuid.uuid4()),
                rollback_no=f"RLB-{sequence_id:04d}",
                breaker_ref=draft.breaker_ref,
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                rollback_level=draft.rollback_level,
                target_state_or_version=draft.target_state_or_version,
                requested_by=draft.requested_by,
                requested_at=draft.requested_at,
                executed_by=draft.executed_by,
                executed_at=draft.executed_at,
                reason=draft.reason,
                execution_status=draft.execution_status,
                validation_status=draft.validation_status,
                validation_result=draft.validation_result,
                recovery_requirements=draft.recovery_requirements,
                decision_basis=draft.decision_basis,
                failure_reason=draft.failure_reason,
            )
            cursor.execute(
                """
                INSERT INTO rollback_records (
                    id, rollback_no, breaker_ref, subject_type, subject_id, rollback_level,
                    target_state_or_version, requested_by, requested_at, executed_by, executed_at,
                    reason, execution_status, validation_status, validation_result,
                    recovery_requirements, decision_basis, failure_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.rollback_no,
                    record.breaker_ref,
                    record.subject_type,
                    record.subject_id,
                    record.rollback_level.value,
                    record.target_state_or_version,
                    record.requested_by,
                    _to_iso(record.requested_at),
                    record.executed_by,
                    _to_iso(record.executed_at),
                    record.reason,
                    record.execution_status.value,
                    record.validation_status.value,
                    record.validation_result,
                    json.dumps(record.recovery_requirements),
                    json.dumps(record.decision_basis, sort_keys=True),
                    record.failure_reason,
                ),
            )
            self.connection.commit()
            return record
        except Exception:
            self.connection.rollback()
            raise

    def list_rollback_records(self, *, subject_type: str, subject_id: str) -> list[RollbackRecord]:
        rows = self.connection.execute(
            """
            SELECT * FROM rollback_records
            WHERE subject_type = ? AND subject_id = ?
            ORDER BY executed_at ASC, rollback_no ASC
            """,
            (subject_type, subject_id),
        ).fetchall()
        return [_row_to_rollback_record(row) for row in rows]

    def get_latest_rollback_record(self, *, subject_type: str, subject_id: str) -> RollbackRecord | None:
        row = self.connection.execute(
            """
            SELECT * FROM rollback_records
            WHERE subject_type = ? AND subject_id = ?
            ORDER BY executed_at DESC, rollback_no DESC
            LIMIT 1
            """,
            (subject_type, subject_id),
        ).fetchone()
        if row is None:
            return None
        return _row_to_rollback_record(row)

    def create_freeze_record(self, draft: RecoveryFreezeRecordDraft) -> RecoveryFreezeRecord:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("INSERT INTO recovery_freeze_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            record = RecoveryFreezeRecord(
                id=str(uuid.uuid4()),
                freeze_no=f"FRZ-{sequence_id:04d}",
                breaker_ref=draft.breaker_ref,
                rollback_ref=draft.rollback_ref,
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                freeze_reason=draft.freeze_reason,
                status=draft.status,
                created_by=draft.created_by,
                created_at=draft.created_at,
                released_by=draft.released_by,
                released_at=draft.released_at,
                manual_conclusion=draft.manual_conclusion,
                responsibility_owner=draft.responsibility_owner,
                unlock_evidence=draft.unlock_evidence,
                unlock_target_state=draft.unlock_target_state,
                governance_audit_ref=draft.governance_audit_ref,
                approval_ref=draft.approval_ref,
            )
            cursor.execute(
                """
                INSERT INTO recovery_freeze_records (
                    id, freeze_no, breaker_ref, rollback_ref, subject_type, subject_id,
                    freeze_reason, status, created_by, created_at, released_by, released_at,
                    manual_conclusion, responsibility_owner, unlock_evidence, unlock_target_state,
                    governance_audit_ref, approval_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.freeze_no,
                    record.breaker_ref,
                    record.rollback_ref,
                    record.subject_type,
                    record.subject_id,
                    record.freeze_reason,
                    record.status.value,
                    record.created_by,
                    _to_iso(record.created_at),
                    record.released_by,
                    _to_iso(record.released_at) if record.released_at is not None else None,
                    record.manual_conclusion,
                    record.responsibility_owner,
                    record.unlock_evidence,
                    record.unlock_target_state.value if record.unlock_target_state is not None else None,
                    record.governance_audit_ref,
                    record.approval_ref,
                ),
            )
            self.connection.commit()
            return record
        except sqlite3.IntegrityError:
            self.connection.rollback()
            existing = self.get_active_freeze_record(subject_type=draft.subject_type, subject_id=draft.subject_id)
            if existing is not None:
                return existing
            raise
        except Exception:
            self.connection.rollback()
            raise

    def get_active_freeze_record(self, *, subject_type: str, subject_id: str) -> RecoveryFreezeRecord | None:
        row = self.connection.execute(
            """
            SELECT * FROM recovery_freeze_records
            WHERE subject_type = ? AND subject_id = ? AND status = 'active'
            LIMIT 1
            """,
            (subject_type, subject_id),
        ).fetchone()
        if row is None:
            return None
        return _row_to_freeze_record(row)

    def release_freeze_record(
        self,
        freeze_no: str,
        *,
        released_by: str,
        released_at: datetime,
        manual_conclusion: str,
        responsibility_owner: str,
        unlock_evidence: str,
        unlock_target_state: RecoveryUnlockTargetState,
        governance_audit_ref: str | None,
        approval_ref: str | None,
    ) -> RecoveryFreezeRecord:
        self.connection.execute(
            """
            UPDATE recovery_freeze_records
            SET status = ?,
                released_by = ?,
                released_at = ?,
                manual_conclusion = ?,
                responsibility_owner = ?,
                unlock_evidence = ?,
                unlock_target_state = ?,
                governance_audit_ref = ?,
                approval_ref = ?
            WHERE freeze_no = ?
            """,
            (
                RecoveryFreezeStatus.RELEASED.value,
                released_by,
                _to_iso(released_at),
                manual_conclusion,
                responsibility_owner,
                unlock_evidence,
                unlock_target_state.value,
                governance_audit_ref,
                approval_ref,
                freeze_no,
            ),
        )
        self.connection.commit()
        row = self.connection.execute(
            "SELECT * FROM recovery_freeze_records WHERE freeze_no = ?",
            (freeze_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"freeze not found: {freeze_no}")
        return _row_to_freeze_record(row)

    def get_record_by_breaker_ref(self, breaker_ref: str) -> CircuitBreakerRecord | None:
        row = self.connection.execute(
            "SELECT * FROM circuit_breaker_records WHERE breaker_no = ? LIMIT 1",
            (breaker_ref,),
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


def _row_to_rollback_record(row: sqlite3.Row) -> RollbackRecord:
    return RollbackRecord(
        id=row["id"],
        rollback_no=row["rollback_no"],
        breaker_ref=row["breaker_ref"],
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        rollback_level=CircuitBreakerRollbackLevel(row["rollback_level"]),
        target_state_or_version=row["target_state_or_version"],
        requested_by=row["requested_by"],
        requested_at=_from_iso(row["requested_at"]),
        executed_by=row["executed_by"],
        executed_at=_from_iso(row["executed_at"]),
        reason=row["reason"],
        execution_status=RollbackExecutionStatus(row["execution_status"]),
        validation_status=RollbackValidationStatus(row["validation_status"]),
        validation_result=row["validation_result"],
        recovery_requirements=tuple(json.loads(row["recovery_requirements"])),
        decision_basis=json.loads(row["decision_basis"]),
        failure_reason=row["failure_reason"],
    )


def _row_to_freeze_record(row: sqlite3.Row) -> RecoveryFreezeRecord:
    unlock_target_state = row["unlock_target_state"]
    return RecoveryFreezeRecord(
        id=row["id"],
        freeze_no=row["freeze_no"],
        breaker_ref=row["breaker_ref"],
        rollback_ref=row["rollback_ref"],
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        freeze_reason=row["freeze_reason"],
        status=RecoveryFreezeStatus(row["status"]),
        created_by=row["created_by"],
        created_at=_from_iso(row["created_at"]),
        released_by=row["released_by"],
        released_at=_from_iso(row["released_at"]) if row["released_at"] is not None else None,
        manual_conclusion=row["manual_conclusion"],
        responsibility_owner=row["responsibility_owner"],
        unlock_evidence=row["unlock_evidence"],
        unlock_target_state=RecoveryUnlockTargetState(unlock_target_state) if unlock_target_state is not None else None,
        governance_audit_ref=row["governance_audit_ref"],
        approval_ref=row["approval_ref"],
    )


def _rollback_execution_status(value: RollbackExecutionStatus | str) -> RollbackExecutionStatus:
    if isinstance(value, RollbackExecutionStatus):
        return value
    return RollbackExecutionStatus(value)


def _rollback_validation_status(value: RollbackValidationStatus | str) -> RollbackValidationStatus:
    if isinstance(value, RollbackValidationStatus):
        return value
    return RollbackValidationStatus(value)


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
