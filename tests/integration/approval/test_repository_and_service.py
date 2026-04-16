from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from datetime import datetime, timezone

from src.domain.approval.models import (
    ApprovalAction,
    ApprovalContextEvent,
    ApprovalDecisionDraft,
    ApprovalDecisionType,
    ApprovalRequestDraft,
    ApprovalStatus,
    RiskLevel,
)
from src.domain.approval.service import ApprovalService
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository


class ApprovalRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = ApprovalRequestRepository(self.connection)
        self.repository.initialize_schema()
        self.service = ApprovalService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_high_risk_action_creates_stable_request_number_and_blocks(self) -> None:
        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="bulk-account-expansion",
                subject_type="experiment",
                subject_id="EXP-0001",
                requested_by="operator-1",
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.risk_level, RiskLevel.HIGH)
        self.assertEqual(result.approval_request.approval_no, "APR-0001")
        self.assertEqual(result.blocking_reason, "approval-required-high-risk")
        self.assertEqual(result.audit_ref, "APR-0001")

    def test_pending_request_is_reused_for_same_subject_and_action(self) -> None:
        action = ApprovalAction(
            action_type="scale-large-volume",
            action_payload={"batch_size": 50},
            subject_type="experiment",
            subject_id="EXP-0002",
            requested_by="operator-2",
        )

        first = self.service.evaluate_action(action)
        second = self.service.evaluate_action(action)

        self.assertEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(self.repository.list_by_subject("experiment", "EXP-0002")), 1)

    def test_repository_create_deduplicates_same_pending_gate_request(self) -> None:
        draft = ApprovalRequestDraft(
            request_type="execution-gate",
            risk_level=RiskLevel.HIGH,
            subject_type="experiment",
            subject_id="EXP-0002",
            action_type="scale-large-volume",
            action_payload={"batch_size": 50},
            action_requested_by="operator-2",
            action_requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            required_approvals=1,
            status=ApprovalStatus.PENDING,
            created_by="operator-2",
        )

        first = self.repository.create(draft)
        second = self.repository.create(draft)

        self.assertEqual(first.approval_no, second.approval_no)
        self.assertEqual(len(self.repository.list_by_subject("experiment", "EXP-0002")), 1)

    def test_repository_does_not_deduplicate_different_request_types(self) -> None:
        execution_gate = ApprovalRequestDraft(
            request_type="execution-gate",
            risk_level=RiskLevel.HIGH,
            subject_type="system",
            subject_id="SYS-0200",
            action_type="resume-after-major-risk-event",
            action_payload={"mode": "recovery"},
            action_requested_by="operator-2",
            action_requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            required_approvals=1,
            status=ApprovalStatus.PENDING,
            created_by="operator-2",
        )
        protected_action = ApprovalRequestDraft(
            request_type="protected-action-governance",
            risk_level=RiskLevel.HIGH,
            subject_type="system",
            subject_id="SYS-0200",
            action_type="resume-after-major-risk-event",
            action_payload={"mode": "recovery"},
            action_requested_by="operator-2",
            action_requested_at=datetime(2026, 4, 16, 0, 1, tzinfo=timezone.utc),
            required_approvals=1,
            status=ApprovalStatus.PENDING,
            created_by="operator-2",
        )

        first = self.repository.create(execution_gate)
        second = self.repository.create(protected_action)

        self.assertNotEqual(first.approval_no, second.approval_no)
        self.assertEqual(len(self.repository.list_by_subject("system", "SYS-0200")), 2)

    def test_different_payload_creates_distinct_request_for_same_action_type(self) -> None:
        first = self.service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0002",
                requested_by="operator-2",
            )
        )
        second = self.service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1500},
                subject_type="experiment",
                subject_id="EXP-0002",
                requested_by="operator-2",
            )
        )

        self.assertNotEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(self.repository.list_by_subject("experiment", "EXP-0002")), 2)

    def test_approved_request_allows_execution(self) -> None:
        action = ApprovalAction(
            action_type="resume-after-major-risk-event",
            subject_type="experiment",
            subject_id="EXP-0003",
            requested_by="operator-3",
        )

        blocked = self.service.evaluate_action(action)
        self.repository.update_status(blocked.approval_request.approval_no, status=ApprovalStatus.APPROVED)
        allowed = self.service.evaluate_action(action)

        self.assertFalse(blocked.allowed)
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.approval_request.status, ApprovalStatus.APPROVED)

    def test_unknown_action_defaults_to_high_risk_and_creates_request(self) -> None:
        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="future-undefined-operation",
                subject_type="system",
                subject_id="SYS-0001",
                requested_by="operator-4",
            )
        )

        self.assertFalse(result.allowed)
        self.assertTrue(result.fallback_used)
        self.assertEqual(result.risk_level, RiskLevel.HIGH)
        self.assertEqual(result.blocking_reason, "approval-required-unknown-action-default-high-risk")
        self.assertEqual(result.approval_request.approval_no, "APR-0001")

    def test_low_risk_action_does_not_create_request(self) -> None:
        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="invoke-validated-skill",
                subject_type="strategy_card",
                subject_id="STR-0001",
                requested_by="operator-5",
            )
        )

        self.assertTrue(result.allowed)
        self.assertIsNone(result.approval_request)
        self.assertEqual(result.audit_ref, "APR-0001")
        self.assertEqual(self.repository.list_by_statuses((ApprovalStatus.PENDING,)), [])
        audit_rows = self.repository.list_by_subject("strategy_card", "STR-0001")
        self.assertEqual(len(audit_rows), 1)
        self.assertEqual(audit_rows[0].status, ApprovalStatus.APPROVED)

    def test_update_status_noop_returns_current_record_without_mutating_timestamp(self) -> None:
        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="bulk-account-expansion",
                subject_type="experiment",
                subject_id="EXP-0004",
                requested_by="operator-6",
            )
        )

        current = self.repository.get_by_approval_no(result.approval_request.approval_no)
        same = self.repository.update_status(result.approval_request.approval_no, status=ApprovalStatus.PENDING)

        self.assertEqual(same.updated_at, current.updated_at)

    def test_approval_history_and_resubmit_are_persisted(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="bulk-account-expansion",
                subject_type="experiment",
                subject_id="EXP-1001",
                requested_by="operator-1",
            )
        )

        self.service.reject(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="need revision",
            occurred_at=datetime(2026, 4, 16, 0, 20, tzinfo=timezone.utc),
        )
        resubmitted = self.service.resubmit(
            blocked.approval_request.approval_no,
            actor="operator-1",
            comment="reduced rollout",
            occurred_at=datetime(2026, 4, 16, 0, 40, tzinfo=timezone.utc),
        )
        detail = self.service.get_request_detail(resubmitted.approval_no)
        original_decisions = self.repository.list_decisions(blocked.approval_request.approval_no)

        self.assertEqual(detail.previous_request.approval_no, blocked.approval_request.approval_no)
        self.assertEqual(
            [decision.decision_type for decision in original_decisions],
            [ApprovalDecisionType.REJECTED, ApprovalDecisionType.RESUBMITTED],
        )

    def test_protected_action_governance_resubmit_requires_capability(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2004-R",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )
        self.service.reject(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="need changes",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        with self.assertRaisesRegex(
            ValueError,
            "protected-action-governance resubmission requires governance_approve or the original initiator with governance_initiate",
        ):
            self.service.resubmit(
                blocked.approval_request.approval_no,
                actor="governor-2",
                capabilities=("governance_initiate",),
                comment="retry",
                occurred_at=datetime(2026, 4, 16, 0, 20, tzinfo=timezone.utc),
            )

        resubmitted = self.service.resubmit(
            blocked.approval_request.approval_no,
            actor="governor-1",
            capabilities=("governance_initiate",),
            comment="retry",
            occurred_at=datetime(2026, 4, 16, 0, 20, tzinfo=timezone.utc),
        )

        self.assertEqual(resubmitted.status, ApprovalStatus.PENDING)
        self.assertEqual(resubmitted.source_approval_no, blocked.approval_request.approval_no)

    def test_protected_action_governance_adjudication_requires_governance_approve(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2004-A",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )
        self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2004-A",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 5, 30, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "governance_approve capability is required for protected-action-governance adjudication",
        ):
            self.service.adjudicate_invalidation(
                blocked.approval_request.approval_no,
                actor="governor-1",
                capabilities=("governance_initiate",),
                final_source="time-window",
                comment="attempted adjudication",
                occurred_at=datetime(2026, 4, 16, 5, 40, tzinfo=timezone.utc),
            )

        decision = self.service.adjudicate_invalidation(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            final_source="time-window",
            comment="approved adjudication",
            occurred_at=datetime(2026, 4, 16, 5, 40, tzinfo=timezone.utc),
        )

        self.assertEqual(decision.decision_type, ApprovalDecisionType.GOVERNANCE_ADJUDICATED)

    def test_terminal_request_cannot_receive_second_decision(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-1002",
                requested_by="operator-2",
            )
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="go",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        with self.assertRaisesRegex(ValueError, "terminal approval requests cannot be directly rewritten"):
            self.service.cancel(blocked.approval_request.approval_no, actor="approver-2", comment="too late")

    def test_protected_action_governance_approval_requires_governance_approve_capability(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2001",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "governance_approve capability is required for protected-action-governance decisions",
        ):
            self.service.approve(
                blocked.approval_request.approval_no,
                actor="governance-approver",
                comment="approved",
                occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
            )

        approved = self.service.approve(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        self.assertEqual(approved.status, ApprovalStatus.APPROVED)

    def test_protected_action_governance_cancel_allows_original_initiator_with_governance_initiate(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )

        cancelled = self.service.cancel(
            blocked.approval_request.approval_no,
            actor="governor-1",
            capabilities=("governance_initiate",),
            comment="withdraw request",
            occurred_at=datetime(2026, 4, 16, 0, 5, tzinfo=timezone.utc),
        )

        self.assertEqual(cancelled.status, ApprovalStatus.CANCELLED)

    def test_protected_action_governance_cancel_rejects_non_initiator_without_governance_approve(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-2003",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "protected-action-governance cancellation requires governance_approve or the original initiator with governance_initiate",
        ):
            self.service.cancel(
                blocked.approval_request.approval_no,
                actor="governor-2",
                capabilities=("governance_initiate",),
                comment="attempted withdrawal",
                occurred_at=datetime(2026, 4, 16, 0, 5, tzinfo=timezone.utc),
            )

    def test_expired_approval_is_invalidated_and_reapproval_created(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                subject_type="experiment",
                subject_id="EXP-1003",
                requested_by="operator-3",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                subject_type="experiment",
                subject_id="EXP-1003",
                requested_by="operator-3",
                requested_at=datetime(2026, 4, 16, 5, 0, tzinfo=timezone.utc),
            )
        )
        detail = self.service.get_request_detail(blocked.approval_request.approval_no)

        self.assertFalse(result.allowed)
        self.assertEqual(detail.request.status, ApprovalStatus.EXPIRED)
        self.assertEqual(detail.invalidation_reason, "approval-expired-high")
        self.assertEqual(result.approval_request.source_approval_no, blocked.approval_request.approval_no)

    def test_context_conflict_requires_governance_adjudication(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-1004",
                requested_by="operator-4",
            )
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 15, tzinfo=timezone.utc),
        )

        self.service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-1004",
                requested_by="operator-4",
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="budget-change-event",
                    occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
                    details={"proposed_amount": 1300},
                ),
                ApprovalContextEvent(
                    event_type="governance-note",
                    occurred_at=datetime(2026, 4, 16, 1, 5, tzinfo=timezone.utc),
                    details={"approval_effect": "preserve"},
                ),
            ),
        )
        adjudication = self.service.adjudicate_invalidation(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            final_source="budget-change-event",
            comment="budget delta exceeds approval window",
            occurred_at=datetime(2026, 4, 16, 1, 10, tzinfo=timezone.utc),
        )
        detail = self.service.get_request_detail(blocked.approval_request.approval_no)

        self.assertFalse(detail.resolution_required)
        self.assertIn("budget-change-event", detail.invalidation_sources)
        self.assertEqual(adjudication.decision_type, ApprovalDecisionType.GOVERNANCE_ADJUDICATED)

    def test_partial_execution_keeps_remaining_scope_for_reapproval(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-1005",
                requested_by="operator-5",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 20, tzinfo=timezone.utc),
        )

        result = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-1005",
                requested_by="operator-5",
                requested_at=datetime(2026, 4, 16, 6, 0, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 5, 30, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 25}},
                ),
            ),
        )
        detail = self.service.get_request_detail(blocked.approval_request.approval_no)

        self.assertEqual(detail.remaining_scope, {"batch_size": 25})
        self.assertEqual(result.approval_request.action_payload["remaining_scope"], {"batch_size": 25})

    def test_partial_execution_reuses_existing_pending_reapproval(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 80},
                subject_type="experiment",
                subject_id="EXP-1006",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        self.service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 20, tzinfo=timezone.utc),
        )

        first = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 80},
                subject_type="experiment",
                subject_id="EXP-1006",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 6, 0, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 5, 20, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 10}},
                ),
            ),
        )
        second = self.service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 80},
                subject_type="experiment",
                subject_id="EXP-1006",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 6, 5, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 5, 25, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 10}},
                ),
            ),
        )

        self.assertEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(self.repository.list_by_subject("experiment", "EXP-1006")), 2)

    def test_status_and_decision_are_rolled_back_together_on_decision_failure(self) -> None:
        blocked = self.service.evaluate_action(
            ApprovalAction(
                action_type="bulk-account-expansion",
                subject_type="experiment",
                subject_id="EXP-1007",
                requested_by="operator-7",
            )
        )

        with self.assertRaises(TypeError):
            self.repository.update_status_with_decision(
                blocked.approval_request.approval_no,
                status=ApprovalStatus.APPROVED,
                decision_draft=ApprovalDecisionDraft(
                    approval_no=blocked.approval_request.approval_no,
                    decision_type=ApprovalDecisionType.APPROVED,
                    actor="approver-1",
                    occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
                    comment="approved",
                    reason_code="manual-approval",
                    metadata={"bad": {"non-json"}},
                ),
            )

        current = self.repository.get_by_approval_no(blocked.approval_request.approval_no)
        self.assertEqual(current.status, ApprovalStatus.PENDING)
        self.assertEqual(self.repository.list_decisions(blocked.approval_request.approval_no), [])


if __name__ == "__main__":
    unittest.main()