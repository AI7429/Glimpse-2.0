from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.approval.models import (
    ApprovalAction,
    ApprovalContextEvent,
    ApprovalDecision,
    ApprovalDecisionDraft,
    ApprovalDecisionType,
    ApprovalRequest,
    ApprovalRequestDetail,
    ApprovalRequestDraft,
    ApprovalStatus,
    RiskLevel,
)
from src.domain.approval.service import ApprovalService, RiskClassificationService


class InMemoryApprovalRequestRepository:
    def __init__(self) -> None:
        self.sequence = 0
        self.records: dict[str, ApprovalRequest] = {}
        self.decisions: list[ApprovalDecision] = []

    def create(self, draft: ApprovalRequestDraft) -> ApprovalRequest:
        self.sequence += 1
        now = datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc)
        record = ApprovalRequest(
            id=f"approval-id-{self.sequence}",
            approval_no=f"APR-{self.sequence:04d}",
            request_type=draft.request_type,
            risk_level=draft.risk_level,
            subject_type=draft.subject_type,
            subject_id=draft.subject_id,
            action_type=draft.action_type,
            action_payload=draft.action_payload,
            action_requested_by=draft.action_requested_by,
            action_requested_at=draft.action_requested_at,
            required_approvals=draft.required_approvals,
            status=draft.status,
            created_by=draft.created_by,
            created_at=now,
            updated_at=now,
            source_approval_no=draft.source_approval_no,
        )
        self.records[record.approval_no] = record
        return record

    def get_by_approval_no(self, approval_no: str) -> ApprovalRequest:
        return self.records[approval_no]

    def update_status(self, approval_no: str, *, status: ApprovalStatus) -> ApprovalRequest:
        current = self.records[approval_no]
        now = current.updated_at if current.status == status else datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc)
        updated = ApprovalRequest(
            id=current.id,
            approval_no=current.approval_no,
            request_type=current.request_type,
            risk_level=current.risk_level,
            subject_type=current.subject_type,
            subject_id=current.subject_id,
            action_type=current.action_type,
            action_payload=current.action_payload,
            action_requested_by=current.action_requested_by,
            action_requested_at=current.action_requested_at,
            required_approvals=current.required_approvals,
            status=status,
            created_by=current.created_by,
            created_at=current.created_at,
            updated_at=now,
            source_approval_no=current.source_approval_no,
        )
        self.records[approval_no] = updated
        return updated

    def update_status_with_decision(
        self,
        approval_no: str,
        *,
        status: ApprovalStatus,
        decision_draft: ApprovalDecisionDraft,
    ) -> ApprovalRequest:
        updated = self.update_status(approval_no, status=status)
        self.record_decision(decision_draft)
        return updated

    def create_resubmitted_request(
        self,
        *,
        decision_draft: ApprovalDecisionDraft,
        request_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        self.record_decision(decision_draft)
        return self.create(request_draft)

    def invalidate_and_create_reapproval(
        self,
        approval_no: str,
        *,
        invalid_status: ApprovalStatus,
        invalidation_decision_draft: ApprovalDecisionDraft,
        reapproval_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        self.update_status(approval_no, status=invalid_status)
        self.record_decision(invalidation_decision_draft)
        return self.create(reapproval_draft)

    def record_decision(self, draft: ApprovalDecisionDraft) -> ApprovalDecision:
        decision = ApprovalDecision(
            id=f"decision-{len(self.decisions) + 1}",
            approval_no=draft.approval_no,
            decision_type=draft.decision_type,
            actor=draft.actor,
            occurred_at=draft.occurred_at,
            comment=draft.comment,
            reason_code=draft.reason_code,
            source_request_no=draft.source_request_no,
            metadata=draft.metadata,
            created_at=draft.occurred_at,
        )
        self.decisions.append(decision)
        return decision

    def list_decisions(self, approval_no: str) -> list[ApprovalDecision]:
        return [decision for decision in self.decisions if decision.approval_no == approval_no]

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        request = self.get_by_approval_no(approval_no)
        decisions = tuple(self.list_decisions(approval_no))
        previous_request = self.records.get(request.source_approval_no) if request.source_approval_no else None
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
        return [
            request
            for request in self.records.values()
            if request.subject_type == subject_type and request.subject_id == subject_id
        ]

    def list_by_statuses(self, statuses: tuple[ApprovalStatus, ...]) -> list[ApprovalRequest]:
        return [request for request in self.records.values() if request.status in statuses]


class ApprovalServiceUnitTests(unittest.TestCase):
    def test_classifies_known_risk_levels(self) -> None:
        classifier = RiskClassificationService()

        self.assertEqual(classifier.classify("reuse-validated-template"), (RiskLevel.LOW, False))
        self.assertEqual(classifier.classify("trial-new-platform"), (RiskLevel.MEDIUM, False))
        self.assertEqual(classifier.classify("bulk-account-expansion"), (RiskLevel.HIGH, False))

    def test_unknown_action_defaults_to_high_risk(self) -> None:
        classifier = RiskClassificationService()

        self.assertEqual(classifier.classify("unknown-action"), (RiskLevel.HIGH, True))

    def test_low_risk_action_passes_without_approval_request(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)

        result = service.evaluate_action(
            ApprovalAction(
                action_type="reuse-validated-template",
                subject_type="strategy_card",
                subject_id="STR-0001",
                requested_by="operator-1",
            )
        )

        self.assertTrue(result.allowed)
        self.assertEqual(result.risk_level, RiskLevel.LOW)
        self.assertFalse(result.approval_required)
        self.assertIsNone(result.approval_request)
        self.assertEqual(result.audit_ref, "APR-0001")
        self.assertEqual(len(repository.records), 1)
        self.assertEqual(repository.records["APR-0001"].status, ApprovalStatus.APPROVED)

    def test_medium_risk_action_is_blocked_until_approved(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)

        result = service.evaluate_action(
            ApprovalAction(
                action_type="trial-new-platform",
                subject_type="experiment",
                subject_id="EXP-0001",
                requested_by="operator-2",
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.risk_level, RiskLevel.MEDIUM)
        self.assertEqual(result.blocking_reason, "approval-required-medium-risk")
        self.assertEqual(result.approval_request.approval_no, "APR-0001")
        self.assertEqual(result.audit_ref, "APR-0001")

    def test_high_risk_action_reuses_pending_request(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        action = ApprovalAction(
            action_type="bulk-account-expansion",
            subject_type="experiment",
            subject_id="EXP-0002",
            requested_by="operator-3",
        )

        first = service.evaluate_action(action)
        second = service.evaluate_action(action)

        self.assertFalse(first.allowed)
        self.assertFalse(second.allowed)
        self.assertEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(repository.records), 1)

    def test_same_action_type_with_different_payload_creates_new_request(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)

        first = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0002",
                requested_by="operator-3",
            )
        )
        second = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 3000},
                subject_type="experiment",
                subject_id="EXP-0002",
                requested_by="operator-3",
            )
        )

        self.assertFalse(first.allowed)
        self.assertFalse(second.allowed)
        self.assertNotEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(repository.records), 2)

    def test_request_type_does_not_reuse_other_flow_request(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)

        first = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-0200",
                requested_by="operator-3",
            ),
            request_type="execution-gate",
        )
        second = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={"mode": "recovery"},
                subject_type="system",
                subject_id="SYS-0200",
                requested_by="operator-3",
            ),
            request_type="protected-action-governance",
        )

        self.assertFalse(first.allowed)
        self.assertFalse(second.allowed)
        self.assertNotEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(repository.records[first.approval_request.approval_no].request_type, "execution-gate")
        self.assertEqual(repository.records[second.approval_request.approval_no].request_type, "protected-action-governance")

    def test_approved_high_risk_action_is_allowed(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        action = ApprovalAction(
            action_type="scale-large-volume",
            subject_type="experiment",
            subject_id="EXP-0003",
            requested_by="operator-4",
        )

        blocked = service.evaluate_action(action)
        repository.update_status(blocked.approval_request.approval_no, status=ApprovalStatus.APPROVED)
        allowed = service.evaluate_action(action)

        self.assertFalse(blocked.allowed)
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.approval_request.status, ApprovalStatus.APPROVED)
        self.assertEqual(allowed.audit_ref, blocked.approval_request.approval_no)

    def test_unknown_action_blocking_reason_explains_fallback(self) -> None:
        service = ApprovalService(InMemoryApprovalRequestRepository())

        result = service.evaluate_action(
            ApprovalAction(
                action_type="mystery-operation",
                subject_type="system",
                subject_id="SYS-0001",
                requested_by="operator-5",
            )
        )

        self.assertFalse(result.allowed)
        self.assertTrue(result.fallback_used)
        self.assertEqual(result.blocking_reason, "approval-required-unknown-action-default-high-risk")
        self.assertEqual(result.audit_ref, result.approval_request.approval_no)

    def test_reject_and_resubmit_preserve_history(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="bulk-account-expansion",
                subject_type="experiment",
                subject_id="EXP-0100",
                requested_by="operator-1",
            )
        )

        rejected = service.reject(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="too risky",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )
        resubmitted = service.resubmit(
            rejected.approval_no,
            actor="operator-1",
            comment="reduced scope",
            occurred_at=datetime(2026, 4, 16, 0, 45, tzinfo=timezone.utc),
        )
        detail = service.get_request_detail(resubmitted.approval_no)

        self.assertEqual(rejected.status, ApprovalStatus.REJECTED)
        self.assertEqual(resubmitted.source_approval_no, rejected.approval_no)
        self.assertEqual(detail.previous_request.approval_no, rejected.approval_no)
        self.assertEqual(
            [decision.decision_type for decision in repository.list_decisions(rejected.approval_no)],
            [ApprovalDecisionType.REJECTED, ApprovalDecisionType.RESUBMITTED],
        )

    def test_protected_action_governance_resubmit_requires_capability(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0200-R",
                requested_by="governor-1",
            ),
            request_type="protected-action-governance",
        )
        service.reject(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="need changes",
        )

        with self.assertRaisesRegex(
            ValueError,
            "protected-action-governance resubmission requires governance_approve or the original initiator with governance_initiate",
        ):
            service.resubmit(
                blocked.approval_request.approval_no,
                actor="governor-2",
                capabilities=("governance_initiate",),
                comment="retry",
            )

        resubmitted = service.resubmit(
            blocked.approval_request.approval_no,
            actor="governor-1",
            capabilities=("governance_initiate",),
            comment="retry",
        )

        self.assertEqual(resubmitted.status, ApprovalStatus.PENDING)
        self.assertEqual(resubmitted.source_approval_no, blocked.approval_request.approval_no)

    def test_protected_action_governance_adjudication_requires_governance_approve(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0200-A",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 10, tzinfo=timezone.utc),
        )
        service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0200-A",
                requested_by="governor-1",
                requested_at=datetime(2026, 4, 16, 5, 30, tzinfo=timezone.utc),
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "governance_approve capability is required for protected-action-governance adjudication",
        ):
            service.adjudicate_invalidation(
                blocked.approval_request.approval_no,
                actor="governor-1",
                capabilities=("governance_initiate",),
                final_source="time-window",
                comment="attempted adjudication",
            )

        decision = service.adjudicate_invalidation(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            final_source="time-window",
            comment="approved adjudication",
        )

        self.assertEqual(decision.decision_type, ApprovalDecisionType.GOVERNANCE_ADJUDICATED)

    def test_terminal_request_cannot_be_directly_rewritten(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-0101",
                requested_by="operator-2",
            )
        )

        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="ok",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        with self.assertRaisesRegex(ValueError, "terminal approval requests cannot be directly rewritten"):
            service.reject(blocked.approval_request.approval_no, actor="approver-2", comment="late reject")

    def test_protected_action_governance_approval_requires_governance_approve_capability(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0200",
                requested_by="governor-1",
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "governance_approve capability is required for protected-action-governance decisions",
        ):
            service.approve(
                blocked.approval_request.approval_no,
                actor="governance-approver",
                comment="approved",
            )

        approved = service.approve(
            blocked.approval_request.approval_no,
            actor="governance-approver",
            capabilities=("governance_approve",),
            comment="approved",
        )

        self.assertEqual(approved.status, ApprovalStatus.APPROVED)

    def test_protected_action_governance_cancel_allows_original_initiator_with_governance_initiate(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0201",
                requested_by="governor-1",
            ),
            request_type="protected-action-governance",
        )

        cancelled = service.cancel(
            blocked.approval_request.approval_no,
            actor="governor-1",
            capabilities=("governance_initiate",),
            comment="withdraw request",
        )

        self.assertEqual(cancelled.status, ApprovalStatus.CANCELLED)

    def test_protected_action_governance_cancel_rejects_non_initiator_without_governance_approve(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="resume-after-major-risk-event",
                action_payload={
                    "mode": "recovery",
                    "protected_action": True,
                    "protected_action_reason": "controlled recovery",
                },
                subject_type="system",
                subject_id="SYS-0202",
                requested_by="governor-1",
            ),
            request_type="protected-action-governance",
        )

        with self.assertRaisesRegex(
            ValueError,
            "protected-action-governance cancellation requires governance_approve or the original initiator with governance_initiate",
        ):
            service.cancel(
                blocked.approval_request.approval_no,
                actor="governor-2",
                capabilities=("governance_initiate",),
                comment="attempted withdrawal",
            )

    def test_expired_approved_request_requires_reapproval(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-0102",
                requested_by="operator-3",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
        )

        result = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-0102",
                requested_by="operator-3",
                requested_at=datetime(2026, 4, 16, 6, 30, tzinfo=timezone.utc),
            )
        )

        previous = repository.get_by_approval_no(blocked.approval_request.approval_no)
        self.assertFalse(result.allowed)
        self.assertEqual(previous.status, ApprovalStatus.EXPIRED)
        self.assertEqual(result.blocking_reason, "approval-expired-reapproval-required")
        self.assertEqual(result.approval_request.source_approval_no, blocked.approval_request.approval_no)

    def test_conflicting_context_signals_require_governance_adjudication(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0103",
                requested_by="operator-4",
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 15, tzinfo=timezone.utc),
        )

        result = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0103",
                requested_by="operator-4",
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="budget-change-event",
                    occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
                    details={"proposed_amount": 1200},
                ),
                ApprovalContextEvent(
                    event_type="governance-note",
                    occurred_at=datetime(2026, 4, 16, 1, 1, tzinfo=timezone.utc),
                    details={"approval_effect": "preserve"},
                ),
            ),
        )
        governance_decision = service.adjudicate_invalidation(
            blocked.approval_request.approval_no,
            actor="governance-1",
            final_source="budget-change-event",
            comment="budget increase exceeds original window",
            occurred_at=datetime(2026, 4, 16, 1, 10, tzinfo=timezone.utc),
        )
        detail = service.get_request_detail(blocked.approval_request.approval_no)

        self.assertFalse(result.allowed)
        self.assertEqual(detail.request.status, ApprovalStatus.CONTEXT_INVALIDATED)
        self.assertFalse(detail.resolution_required)
        self.assertIn("budget-change-event", detail.invalidation_sources)
        self.assertEqual(governance_decision.decision_type, ApprovalDecisionType.GOVERNANCE_ADJUDICATED)

    def test_missing_requested_at_uses_latest_context_event_time(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)

        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0103B",
                requested_by="operator-4",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 15, tzinfo=timezone.utc),
        )

        result = service.evaluate_action(
            ApprovalAction(
                action_type="increase-budget",
                action_payload={"amount": 1000},
                subject_type="experiment",
                subject_id="EXP-0103B",
                requested_by="operator-4",
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="budget-change-event",
                    occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
                    details={"proposed_amount": 1200},
                ),
            ),
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.approval_request.action_requested_at, datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc))
        detail = service.get_request_detail(blocked.approval_request.approval_no)
        self.assertEqual(detail.request.status, ApprovalStatus.CONTEXT_INVALIDATED)

    def test_partial_execution_remaining_scope_is_carried_into_reapproval(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-0104",
                requested_by="operator-5",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        result = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-0104",
                requested_by="operator-5",
                requested_at=datetime(2026, 4, 16, 8, 0, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 7, 0, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 40}},
                ),
            ),
        )
        detail = service.get_request_detail(blocked.approval_request.approval_no)

        self.assertFalse(result.allowed)
        self.assertEqual(detail.remaining_scope, {"batch_size": 40})
        self.assertEqual(result.approval_request.action_payload["remaining_scope"], {"batch_size": 40})

    def test_partial_execution_reuses_existing_reapproval_request(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-0105",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        first = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-0105",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 8, 0, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 7, 0, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 40}},
                ),
            ),
        )
        second = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                action_payload={"batch_size": 100},
                subject_type="experiment",
                subject_id="EXP-0105",
                requested_by="operator-6",
                requested_at=datetime(2026, 4, 16, 8, 5, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="partial-execution",
                    occurred_at=datetime(2026, 4, 16, 7, 5, tzinfo=timezone.utc),
                    details={"remaining_scope": {"batch_size": 40}},
                ),
            ),
        )

        self.assertEqual(first.approval_request.approval_no, second.approval_request.approval_no)
        self.assertEqual(len(repository.records), 2)

    def test_unknown_risk_event_level_invalidates_instead_of_crashing(self) -> None:
        repository = InMemoryApprovalRequestRepository()
        service = ApprovalService(repository)
        blocked = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-0106",
                requested_by="operator-7",
                requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            )
        )
        service.approve(
            blocked.approval_request.approval_no,
            actor="approver-1",
            comment="approved",
            occurred_at=datetime(2026, 4, 16, 0, 30, tzinfo=timezone.utc),
        )

        result = service.evaluate_action(
            ApprovalAction(
                action_type="scale-large-volume",
                subject_type="experiment",
                subject_id="EXP-0106",
                requested_by="operator-7",
                requested_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
            ),
            context_events=(
                ApprovalContextEvent(
                    event_type="risk-event",
                    occurred_at=datetime(2026, 4, 16, 1, 0, tzinfo=timezone.utc),
                    details={"new_risk_level": "critical"},
                ),
            ),
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "approval-context-invalidated-reapproval-required")
        self.assertEqual(repository.get_by_approval_no(blocked.approval_request.approval_no).status, ApprovalStatus.CONTEXT_INVALIDATED)


if __name__ == "__main__":
    unittest.main()
