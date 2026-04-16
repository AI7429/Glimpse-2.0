from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from src.domain.approval.models import (
    ApprovalDecision,
    ApprovalDecisionDraft,
    ApprovalDecisionType,
    ApprovalRequest,
    ApprovalRequestDetail,
    ApprovalRequestDraft,
    ApprovalStatus,
    RiskLevel,
)
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class ApprovalRequestRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        LedgerRepository(self.connection).initialize_schema()
        self._ensure_gate_uniqueness_index()

    def create(self, draft: ApprovalRequestDraft) -> ApprovalRequest:
        normalized_payload = json.dumps(draft.action_payload, sort_keys=True)
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            approval_no = self._insert_request(cursor, draft)
            self.connection.commit()
        except sqlite3.IntegrityError:
            self.connection.rollback()
            if draft.required_approvals > 0 and draft.status in {ApprovalStatus.PENDING, ApprovalStatus.APPROVED}:
                existing = self._get_existing_gate_request(
                    draft.request_type,
                    draft.subject_type,
                    draft.subject_id,
                    draft.action_type,
                    normalized_payload,
                )
                if existing is not None:
                    return existing
            raise
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_approval_no(approval_no)

    def update_status_with_decision(
        self,
        approval_no: str,
        *,
        status: ApprovalStatus,
        decision_draft: ApprovalDecisionDraft,
    ) -> ApprovalRequest:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            current = self._get_by_approval_no(cursor, approval_no)
            if current.status == status:
                self.connection.rollback()
                return current
            cursor.execute(
                "UPDATE approval_requests SET status = ?, updated_at = ? WHERE approval_no = ?",
                (status.value, _to_iso(_utc_now()), approval_no),
            )
            self._insert_decision(cursor, decision_draft)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_approval_no(approval_no)

    def create_resubmitted_request(
        self,
        *,
        decision_draft: ApprovalDecisionDraft,
        request_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            self._insert_decision(cursor, decision_draft)
            approval_no = self._insert_request(cursor, request_draft)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_approval_no(approval_no)

    def invalidate_and_create_reapproval(
        self,
        approval_no: str,
        *,
        invalid_status: ApprovalStatus,
        invalidation_decision_draft: ApprovalDecisionDraft,
        reapproval_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            current = self._get_by_approval_no(cursor, approval_no)
            if current.status != invalid_status:
                cursor.execute(
                    "UPDATE approval_requests SET status = ?, updated_at = ? WHERE approval_no = ?",
                    (invalid_status.value, _to_iso(_utc_now()), approval_no),
                )
            self._insert_decision(cursor, invalidation_decision_draft)
            new_approval_no = self._insert_request(cursor, reapproval_draft)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_approval_no(new_approval_no)

    def get_by_approval_no(self, approval_no: str) -> ApprovalRequest:
        return self._get_by_approval_no(self.connection, approval_no)

    def update_status(self, approval_no: str, *, status: ApprovalStatus) -> ApprovalRequest:
        current = self.get_by_approval_no(approval_no)
        if current.status == status:
            return current
        self.connection.execute(
            "UPDATE approval_requests SET status = ?, updated_at = ? WHERE approval_no = ?",
            (status.value, _to_iso(_utc_now()), approval_no),
        )
        self.connection.commit()
        return self.get_by_approval_no(approval_no)

    def record_decision(self, draft: ApprovalDecisionDraft) -> ApprovalDecision:
        decision = self._build_decision(draft)
        self._insert_decision(self.connection, draft, decision=decision)
        self.connection.commit()
        return decision

    def list_decisions(self, approval_no: str) -> list[ApprovalDecision]:
        rows = self.connection.execute(
            """
            SELECT * FROM approval_decisions
            WHERE approval_no = ?
            ORDER BY occurred_at ASC, created_at ASC, id ASC
            """,
            (approval_no,),
        ).fetchall()
        return [_row_to_decision(row) for row in rows]

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        request = self.get_by_approval_no(approval_no)
        decisions = tuple(self.list_decisions(approval_no))
        previous_request = None
        if request.source_approval_no:
            try:
                previous_request = self.get_by_approval_no(request.source_approval_no)
            except LookupError:
                previous_request = None
        invalidation = next(
            (
                decision
                for decision in reversed(decisions)
                if decision.decision_type
                in {ApprovalDecisionType.EXPIRED, ApprovalDecisionType.CONTEXT_INVALIDATED}
            ),
            None,
        )
        adjudication = next(
            (
                decision
                for decision in reversed(decisions)
                if decision.decision_type == ApprovalDecisionType.GOVERNANCE_ADJUDICATED
            ),
            None,
        )
        metadata = invalidation.metadata if invalidation is not None else {}
        return ApprovalRequestDetail(
            request=request,
            decisions=decisions,
            previous_request=previous_request,
            invalidation_reason=invalidation.reason_code if invalidation is not None else None,
            invalidation_sources=tuple(metadata.get("sources", [])),
            resolution_required=bool(metadata.get("resolution_required", False)) and adjudication is None,
            remaining_scope=metadata.get("remaining_scope"),
        )

    def list_by_subject(self, subject_type: str, subject_id: str) -> list[ApprovalRequest]:
        rows = self.connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE subject_type = ? AND subject_id = ?
            ORDER BY created_at ASC, approval_no ASC
            """,
            (subject_type, subject_id),
        ).fetchall()
        return [_row_to_request(row) for row in rows]

    def list_by_statuses(self, statuses: tuple[ApprovalStatus, ...]) -> list[ApprovalRequest]:
        rows = self.connection.execute(
            f"SELECT * FROM approval_requests WHERE status IN ({','.join('?' for _ in statuses)}) ORDER BY created_at ASC, approval_no ASC",
            tuple(status.value for status in statuses),
        ).fetchall()
        return [_row_to_request(row) for row in rows]

    def _ensure_gate_uniqueness_index(self) -> None:
        self.connection.execute("DROP INDEX IF EXISTS idx_approval_requests_active_gate")
        self.connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_approval_requests_active_gate
            ON approval_requests(request_type, subject_type, subject_id, action_type, action_payload)
            WHERE required_approvals > 0 AND status IN ('pending', 'approved')
            """
        )
        self.connection.commit()

    def _get_existing_gate_request(
        self,
        request_type: str,
        subject_type: str,
        subject_id: str,
        action_type: str,
        action_payload: str,
    ) -> ApprovalRequest | None:
        row = self.connection.execute(
            """
            SELECT * FROM approval_requests
                        WHERE request_type = ?
                            AND subject_type = ?
              AND subject_id = ?
              AND action_type = ?
              AND action_payload = ?
              AND required_approvals > 0
              AND status IN ('pending', 'approved')
            ORDER BY created_at DESC, approval_no DESC
            LIMIT 1
            """,
            (request_type, subject_type, subject_id, action_type, action_payload),
        ).fetchone()
        if row is None:
            return None
        return _row_to_request(row)

    def _insert_request(self, cursor: sqlite3.Connection | sqlite3.Cursor, draft: ApprovalRequestDraft) -> str:
        now = _utc_now()
        normalized_payload = json.dumps(draft.action_payload, sort_keys=True)
        cursor.execute("INSERT INTO approval_request_sequence DEFAULT VALUES")
        sequence_id = cursor.lastrowid
        approval_no = f"APR-{sequence_id:04d}"
        approval_id = str(uuid.uuid4())
        cursor.execute(
            """
            INSERT INTO approval_requests (
                id,
                approval_no,
                request_type,
                risk_level,
                subject_type,
                subject_id,
                action_type,
                action_payload,
                action_requested_by,
                action_requested_at,
                required_approvals,
                status,
                created_by,
                source_approval_no,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                approval_id,
                approval_no,
                draft.request_type,
                draft.risk_level.value,
                draft.subject_type,
                draft.subject_id,
                draft.action_type,
                normalized_payload,
                draft.action_requested_by,
                _to_iso(draft.action_requested_at),
                draft.required_approvals,
                draft.status.value,
                draft.created_by,
                draft.source_approval_no,
                _to_iso(now),
                _to_iso(now),
            ),
        )
        return approval_no

    def _build_decision(self, draft: ApprovalDecisionDraft) -> ApprovalDecision:
        return ApprovalDecision(
            id=str(uuid.uuid4()),
            approval_no=draft.approval_no,
            decision_type=draft.decision_type,
            actor=draft.actor,
            occurred_at=draft.occurred_at,
            comment=draft.comment,
            reason_code=draft.reason_code,
            source_request_no=draft.source_request_no,
            metadata=draft.metadata,
            created_at=_utc_now(),
        )

    def _insert_decision(
        self,
        cursor: sqlite3.Connection | sqlite3.Cursor,
        draft: ApprovalDecisionDraft,
        *,
        decision: ApprovalDecision | None = None,
    ) -> ApprovalDecision:
        decision = decision or self._build_decision(draft)
        cursor.execute(
            """
            INSERT INTO approval_decisions (
                id,
                approval_no,
                decision_type,
                actor,
                occurred_at,
                comment,
                reason_code,
                source_request_no,
                metadata,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                decision.id,
                decision.approval_no,
                decision.decision_type.value,
                decision.actor,
                _to_iso(decision.occurred_at),
                decision.comment,
                decision.reason_code,
                decision.source_request_no,
                json.dumps(decision.metadata, sort_keys=True),
                _to_iso(decision.created_at),
            ),
        )
        return decision

    def _get_by_approval_no(
        self,
        cursor: sqlite3.Connection | sqlite3.Cursor,
        approval_no: str,
    ) -> ApprovalRequest:
        row = cursor.execute(
            "SELECT * FROM approval_requests WHERE approval_no = ?",
            (approval_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"approval request not found: {approval_no}")
        return _row_to_request(row)


def _row_to_request(row: sqlite3.Row) -> ApprovalRequest:
    return ApprovalRequest(
        id=row["id"],
        approval_no=row["approval_no"],
        request_type=row["request_type"],
        risk_level=RiskLevel(row["risk_level"]),
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        action_type=row["action_type"],
        action_payload=json.loads(row["action_payload"]),
        action_requested_by=row["action_requested_by"],
        action_requested_at=_from_iso(row["action_requested_at"]),
        required_approvals=row["required_approvals"],
        status=ApprovalStatus(row["status"]),
        created_by=row["created_by"],
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
        source_approval_no=row["source_approval_no"],
    )


def _row_to_decision(row: sqlite3.Row) -> ApprovalDecision:
    return ApprovalDecision(
        id=row["id"],
        approval_no=row["approval_no"],
        decision_type=ApprovalDecisionType(row["decision_type"]),
        actor=row["actor"],
        occurred_at=_from_iso(row["occurred_at"]),
        comment=row["comment"],
        reason_code=row["reason_code"],
        source_request_no=row["source_request_no"],
        metadata=json.loads(row["metadata"]),
        created_at=_from_iso(row["created_at"]),
    )


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
