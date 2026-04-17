from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.control import CircuitBreakerService
from src.domain.control.models import CircuitBreakerEvaluationSnapshot
from src.domain.approval import ApprovalAction
from src.domain.approval import ApprovalService
from src.domain.approval.models import ApprovalStatus
from src.domain.control import GovernanceCapability, ProtectedActionAuditEvent, ProtectedActionRequest, ProtectedActionService
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository
from src.infrastructure.persistence.control.repository import CircuitBreakerRepository, ProtectedActionRepository


class ProtectedActionRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.approval_repository = ApprovalRequestRepository(self.connection)
        self.repository = ProtectedActionRepository(self.connection)
        self.circuit_breaker_repository = CircuitBreakerRepository(self.connection)
        self.repository.initialize_schema()
        self.approval_service = ApprovalService(self.approval_repository)
        self.circuit_breaker_service = CircuitBreakerService(self.circuit_breaker_repository)
        self.service = ProtectedActionService(
            self.repository,
            self.approval_service,
            circuit_breaker_service=self.circuit_breaker_service,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_default_protected_action_rules_seed_is_stable(self) -> None:
        first = [rule.action_type for rule in self.repository.list_active_rules()]
        self.repository.initialize_schema()
        second = [rule.action_type for rule in self.repository.list_active_rules()]

        self.assertEqual(first, second)
        self.assertEqual(len(second), 9)
        self.assertIn("execute-high-risk-recovery", second)
        self.assertIn("start-high-risk-experiment", second)
        self.assertIn("stop-high-risk-experiment", second)
        self.assertIn("rollback-high-risk-experiment", second)

    def test_forbidden_action_is_blocked_and_audited(self) -> None:
        result = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="modify-hard-boundary",
                subject_type="system",
                subject_id="SYS-1001",
                requested_by="governor-1",
                reason="raise cap",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        detail = self.service.get_action_detail(
            action_type="modify-hard-boundary",
            subject_type="system",
            subject_id="SYS-1001",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-forbidden")
        self.assertEqual(len(detail.audits), 1)
        self.assertEqual(detail.audits[0].event_type, ProtectedActionAuditEvent.BLOCKED)

    def test_governed_action_requires_approval_then_independent_confirmation(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "protected-action-governance-approval-required")
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        confirmation_required = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 11, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        confirmed = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
            before_state={"mode": "paused"},
            after_state={"mode": "recovery"},
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-1002",
        )

        self.assertFalse(confirmation_required.allowed)
        self.assertEqual(confirmation_required.blocking_reason, "protected-action-double-confirmation-required")
        self.assertTrue(confirmed.allowed)
        self.assertEqual(
            [audit.event_type for audit in detail.audits],
            [
                ProtectedActionAuditEvent.REVIEW_REQUIRED,
                ProtectedActionAuditEvent.CONFIRMATION_REQUIRED,
                ProtectedActionAuditEvent.CONFIRMED,
            ],
        )
        self.assertEqual(detail.audits[-1].metadata["before_state"], {"mode": "paused"})
        self.assertEqual(detail.audits[-1].metadata["after_state"], {"mode": "recovery"})

    def test_same_actor_confirmation_is_rejected(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1003",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        rejected = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1003",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-1",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-1003",
        )

        self.assertFalse(rejected.allowed)
        self.assertEqual(rejected.blocking_reason, "protected-action-confirmer-must-differ")
        self.assertEqual(detail.audits[-1].event_type, ProtectedActionAuditEvent.CONFIRMATION_REJECTED)

    def test_confirmation_rejects_approval_bound_to_other_subject(self) -> None:
        first = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-2001",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        second = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-2002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 1, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            first.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        rejected = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-2002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=first.approval_ref,
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-2002",
        )

        self.assertFalse(rejected.allowed)
        self.assertEqual(rejected.blocking_reason, "protected-action-approval-binding-mismatch")
        self.assertEqual(detail.audits[-1].metadata["approval_binding_error"], "protected-action-approval-binding-mismatch")
        self.assertEqual(second.approval_ref, "APR-0002")

    def test_confirmation_rejects_forged_initiator_identity(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-2003",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        rejected = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-2003",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-9",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-2003",
        )

        self.assertFalse(rejected.allowed)
        self.assertEqual(rejected.blocking_reason, "protected-action-initiator-mismatch")
        self.assertEqual(detail.audits[-1].actor, "governor-2")
        self.assertEqual(detail.audits[-1].metadata["expected_initiator"], "governor-1")
        self.assertEqual(detail.audits[-1].metadata["provided_initiator"], "governor-9")

    def test_confirmation_rejects_expired_governance_approval(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-2004",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )

        rejected = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-2004",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 5, 30, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
        )
        expired_detail = self.approval_service.get_request_detail(blocked.approval_ref)
        action_detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-2004",
        )

        self.assertFalse(rejected.allowed)
        self.assertEqual(rejected.blocking_reason, "approval-expired-reapproval-required")
        self.assertNotEqual(rejected.approval_ref, blocked.approval_ref)
        self.assertEqual(expired_detail.request.status, ApprovalStatus.EXPIRED)
        self.assertEqual(action_detail.audits[-1].metadata["requested_approval_no"], blocked.approval_ref)
        self.assertEqual(action_detail.audits[-1].metadata["effective_approval_no"], rejected.approval_ref)

    def test_confirmed_action_is_allowed_on_follow_up_evaluate(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )
        confirmed = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
            before_state={"mode": "paused"},
            after_state={"mode": "recovery"},
        )

        allowed = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 13, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-1005",
        )

        self.assertTrue(confirmed.allowed)
        self.assertTrue(allowed.allowed)
        self.assertFalse(allowed.double_confirm_required)
        self.assertEqual(detail.audits[-1].event_type, ProtectedActionAuditEvent.AUTHORIZED)
        self.assertEqual(detail.audits[-1].metadata["confirmed_audit_ref"], detail.audits[-2].audit_no)

    def test_protected_action_approval_is_not_reused_from_execution_gate_flow(self) -> None:
        execution_gate = self.approval_service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )

        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 1, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(execution_gate.allowed)
        self.assertFalse(blocked.allowed)
        self.assertNotEqual(execution_gate.approval_request.approval_no, blocked.approval_ref)

        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )
        confirmed = self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1005",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
        )

        self.assertTrue(confirmed.allowed)

    def test_confirmed_action_is_not_reused_for_different_follow_up_requester(self) -> None:
        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1006",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        self.approval_service.approve(
            blocked.approval_ref,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )
        self.service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1006",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 12, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no=blocked.approval_ref,
        )

        allowed = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-1006",
                requested_by="governor-3",
                requested_at=datetime(2026, 4, 16, 0, 13, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(allowed.allowed)
        self.assertEqual(allowed.blocking_reason, "protected-action-governance-approval-required")
        self.assertNotEqual(allowed.approval_ref, blocked.approval_ref)

    def test_detail_query_is_read_only(self) -> None:
        self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="modify-hard-boundary",
                subject_type="system",
                subject_id="SYS-1004",
                requested_by="governor-1",
                reason="raise cap",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        first = self.service.get_action_detail(
            action_type="modify-hard-boundary",
            subject_type="system",
            subject_id="SYS-1004",
        )
        second = self.service.get_action_detail(
            action_type="modify-hard-boundary",
            subject_type="system",
            subject_id="SYS-1004",
        )

        self.assertEqual(len(first.audits), 1)
        self.assertEqual(len(second.audits), 1)

    def test_active_circuit_breaker_blocks_protected_action_before_approval_flow(self) -> None:
        self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-3001",
                observed_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )

        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-3001",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 1, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-3001",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "circuit-breaker-active")
        self.assertEqual(blocked.breaker_ref, "CBR-0001")
        self.assertEqual(len(detail.audits), 1)
        self.assertEqual(detail.audits[0].event_type, ProtectedActionAuditEvent.BLOCKED)
        self.assertEqual(detail.audits[0].metadata["breaker_ref"], "CBR-0001")

    def test_payload_cannot_bypass_active_circuit_breaker_gate(self) -> None:
        self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-3002",
                observed_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )

        blocked = self.service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"allow_active_breaker_refs": ["CBR-0001"]},
                subject_type="system",
                subject_id="SYS-3002",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 1, tzinfo=timezone.utc),
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "circuit-breaker-active")
        detail = self.service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-3002",
        )
        self.assertEqual(len(detail.audits), 1)
        self.assertEqual(detail.audits[0].metadata["breaker_ref"], "CBR-0001")


if __name__ == "__main__":
    unittest.main()