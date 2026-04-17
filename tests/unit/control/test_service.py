from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.approval.models import ApprovalGateResult, ApprovalRequest, ApprovalRequestDetail, ApprovalStatus, RiskLevel
from src.domain.control.models import (
    CircuitBreakerGateResult,
    CircuitBreakerRollbackLevel,
    CircuitBreakerScope,
    CircuitBreakerSeverity,
    GovernanceCapability,
    ProtectedActionAudit,
    ProtectedActionAuditDraft,
    ProtectedActionAuditEvent,
    ProtectedActionBlockMode,
    ProtectedActionRequest,
    ProtectedActionRule,
    ProtectedActionRuleStatus,
    ProtectionLevel,
)
from src.domain.control.service import ProtectedActionService


class InMemoryProtectedActionRepository:
    def __init__(self, rules: list[ProtectedActionRule]) -> None:
        self.rules = {rule.action_type: rule for rule in rules}
        self.audits: list[ProtectedActionAudit] = []

    def get_active_rule(self, action_type: str) -> ProtectedActionRule | None:
        rule = self.rules.get(action_type)
        if rule is None or rule.status != ProtectedActionRuleStatus.ACTIVE:
            return None
        return rule

    def list_active_rules(self) -> list[ProtectedActionRule]:
        return [rule for rule in self.rules.values() if rule.status == ProtectedActionRuleStatus.ACTIVE]

    def record_audit(self, draft: ProtectedActionAuditDraft) -> ProtectedActionAudit:
        audit = ProtectedActionAudit(
            id=f"audit-id-{len(self.audits) + 1}",
            audit_no=f"PAA-{len(self.audits) + 1:04d}",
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
            created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
        )
        self.audits.append(audit)
        return audit

    def get_action_detail(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
    ):
        return type("Detail", (), {"rule": self.get_active_rule(action_type), "audits": tuple(
            audit
            for audit in self.audits
            if audit.action_type == action_type and audit.subject_type == subject_type and audit.subject_id == subject_id
        )})()


class FakeApprovalService:
    def __init__(
        self,
        *,
        allowed: bool,
        approval_no: str = "APR-0001",
        status: ApprovalStatus = ApprovalStatus.PENDING,
        blocking_reason: str | None = None,
        request_type: str = "protected-action-governance",
        request_subject_type: str = "system",
        request_subject_id: str = "SYS-1",
        request_action_type: str = "execute-high-risk-recovery",
        request_action_payload: dict[str, object] | None = None,
    ) -> None:
        self.allowed = allowed
        self.approval_no = approval_no
        self.status = status
        self.blocking_reason = blocking_reason
        self.request_type = request_type
        self.request_subject_type = request_subject_type
        self.request_subject_id = request_subject_id
        self.request_action_type = request_action_type
        self.request_action_payload = request_action_payload

    def evaluate_action(self, action, *, request_type: str = "execution-gate", context_events=()):
        request = ApprovalRequest(
            id="approval-id-1",
            approval_no=self.approval_no,
            request_type=request_type,
            risk_level=RiskLevel.HIGH,
            subject_type=action.subject_type,
            subject_id=action.subject_id,
            action_type=action.action_type,
            action_payload=action.action_payload,
            action_requested_by=action.requested_by,
            action_requested_at=action.requested_at,
            required_approvals=1,
            status=self.status,
            created_by=action.requested_by,
            created_at=action.requested_at,
            updated_at=action.requested_at,
        )
        return ApprovalGateResult(
            allowed=self.allowed,
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            approval_request=request,
            blocking_reason=self.blocking_reason if not self.allowed else None,
            audit_ref=self.approval_no,
        )

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        action_payload = self.request_action_payload
        if action_payload is None:
            action_payload = {
                "protected_action": True,
                "protected_action_reason": "controlled recovery",
                "protected_action_initiator": "governor-1",
            }
        request = ApprovalRequest(
            id="approval-id-1",
            approval_no=approval_no,
            request_type=self.request_type,
            risk_level=RiskLevel.HIGH,
            subject_type=self.request_subject_type,
            subject_id=self.request_subject_id,
            action_type=self.request_action_type,
            action_payload=action_payload,
            action_requested_by="initiator-1",
            action_requested_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            required_approvals=1,
            status=self.status,
            created_by="initiator-1",
            created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
        )
        return ApprovalRequestDetail(request=request, decisions=())


class FakeCircuitBreakerService:
    def __init__(self, result: CircuitBreakerGateResult | None = None) -> None:
        self.result = result or CircuitBreakerGateResult(allowed=True, blocking_reason=None)
        self.requests = []

    def evaluate_execution(self, request):
        self.requests.append(request)
        return self.result


def _rule(
    action_type: str,
    *,
    protection_level: ProtectionLevel = ProtectionLevel.HARD,
    block_mode: ProtectedActionBlockMode = ProtectedActionBlockMode.FORBID,
    extra_approval_required: bool = False,
    double_confirm_required: bool = False,
) -> ProtectedActionRule:
    now = datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc)
    return ProtectedActionRule(
        id=f"rule-{action_type}",
        action_type=action_type,
        protection_level=protection_level,
        block_mode=block_mode,
        extra_approval_required=extra_approval_required,
        double_confirm_required=double_confirm_required,
        status=ProtectedActionRuleStatus.ACTIVE,
        updated_reason="test seed",
        created_at=now,
        updated_at=now,
    )


class ProtectedActionServiceUnitTests(unittest.TestCase):
    def test_forbidden_action_is_blocked_and_audited(self) -> None:
        repository = InMemoryProtectedActionRepository([_rule("modify-hard-boundary")])
        service = ProtectedActionService(repository, FakeApprovalService(allowed=False))

        result = service.evaluate_action(
            ProtectedActionRequest(
                action_type="modify-hard-boundary",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="attempt change limit",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-forbidden")
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.BLOCKED)

    def test_governance_initiate_capability_is_required(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(repository, FakeApprovalService(allowed=False))

        result = service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="operator-1",
                reason="resume traffic",
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-governance-initiate-required")
        self.assertEqual(result.required_capabilities, (
            GovernanceCapability.INITIATE,
            GovernanceCapability.APPROVE,
            GovernanceCapability.CONFIRM,
        ))

    def test_governed_action_requires_governance_approval_before_execution(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(repository, FakeApprovalService(allowed=False, approval_no="APR-0042"))

        result = service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(result.approval_ref, "APR-0042")
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.REVIEW_REQUIRED)

    def test_same_actor_cannot_complete_double_confirmation(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(repository, FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED))

        result = service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-1",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0042",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-confirmer-must-differ")
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.CONFIRMATION_REJECTED)

    def test_confirmation_rejects_mismatched_approval_binding(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(
            repository,
            FakeApprovalService(
                allowed=True,
                status=ApprovalStatus.APPROVED,
                request_subject_id="SYS-OTHER",
            ),
        )

        result = service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0042",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-approval-binding-mismatch")
        self.assertEqual(repository.audits[-1].metadata["approval_binding_error"], "protected-action-approval-binding-mismatch")

    def test_confirmation_rejects_forged_initiator(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(repository, FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED))

        result = service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            initiator="governor-9",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0042",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-initiator-mismatch")
        self.assertEqual(repository.audits[-1].actor, "governor-2")
        self.assertEqual(repository.audits[-1].metadata["expected_initiator"], "governor-1")
        self.assertEqual(repository.audits[-1].metadata["provided_initiator"], "governor-9")

    def test_confirmation_rejects_expired_approval_from_gate_revalidation(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(
            repository,
            FakeApprovalService(
                allowed=False,
                approval_no="APR-0043",
                status=ApprovalStatus.APPROVED,
                blocking_reason="approval-expired-reapproval-required",
            ),
        )

        result = service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0042",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "approval-expired-reapproval-required")
        self.assertEqual(result.approval_ref, "APR-0043")
        self.assertEqual(repository.audits[-1].metadata["requested_approval_no"], "APR-0042")
        self.assertEqual(repository.audits[-1].metadata["effective_approval_no"], "APR-0043")

    def test_confirmed_action_is_authorized_on_follow_up_evaluate(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        approval_service = FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED)
        service = ProtectedActionService(repository, approval_service)
        request = ProtectedActionRequest(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-1",
            requested_by="governor-1",
            reason="controlled recovery",
        )

        confirmed = service.confirm_action(
            request,
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0001",
        )
        allowed = service.evaluate_action(
            request,
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertTrue(confirmed.allowed)
        self.assertTrue(allowed.allowed)
        self.assertFalse(allowed.double_confirm_required)
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.AUTHORIZED)
        self.assertEqual(repository.audits[-1].metadata["confirmed_audit_ref"], repository.audits[-2].audit_no)

    def test_confirmed_action_is_not_reused_by_different_follow_up_actor(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        approval_service = FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED)
        service = ProtectedActionService(repository, approval_service)

        confirmed = service.confirm_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            initiator="governor-1",
            confirmer="governor-2",
            capabilities=(GovernanceCapability.CONFIRM,),
            approval_no="APR-0001",
        )
        allowed = service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-3",
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertTrue(confirmed.allowed)
        self.assertFalse(allowed.allowed)
        self.assertEqual(allowed.blocking_reason, "protected-action-double-confirmation-required")
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.CONFIRMATION_REQUIRED)

    def test_protected_action_is_blocked_by_active_circuit_breaker(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        breaker_service = FakeCircuitBreakerService(
            CircuitBreakerGateResult(
                allowed=False,
                blocking_reason="circuit-breaker-active",
                breaker_ref="CBR-0007",
                blocked_scope=CircuitBreakerScope.SYSTEM,
                severity=CircuitBreakerSeverity.CRITICAL,
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                recovery_requirements=("review-critical-risk-events",),
                decision_basis={"selected_rule_code": "major-risk-events"},
            )
        )
        service = ProtectedActionService(
            repository,
            FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED),
            circuit_breaker_service=breaker_service,
        )

        blocked = service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="system",
                subject_id="SYS-9",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "circuit-breaker-active")
        self.assertEqual(blocked.breaker_ref, "CBR-0007")
        self.assertEqual(blocked.blocked_scope, CircuitBreakerScope.SYSTEM)
        self.assertEqual(blocked.recovery_requirements, ("review-critical-risk-events",))
        self.assertEqual(repository.audits[-1].event_type, ProtectedActionAuditEvent.BLOCKED)
        self.assertEqual(repository.audits[-1].metadata["breaker_ref"], "CBR-0007")
        self.assertTrue(breaker_service.requests[-1].is_high_risk)

    def test_payload_cannot_smuggle_active_breaker_bypass(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        breaker_service = FakeCircuitBreakerService(
            CircuitBreakerGateResult(
                allowed=False,
                blocking_reason="circuit-breaker-active",
                breaker_ref="CBR-0007",
                blocked_scope=CircuitBreakerScope.SYSTEM,
                severity=CircuitBreakerSeverity.CRITICAL,
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                recovery_requirements=("review-critical-risk-events",),
                decision_basis={"selected_rule_code": "major-risk-events"},
            )
        )
        service = ProtectedActionService(
            repository,
            FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED),
            circuit_breaker_service=breaker_service,
        )

        blocked = service.evaluate_action(
            ProtectedActionRequest(
                action_type="execute-high-risk-recovery",
                action_payload={"allow_active_breaker_refs": ["CBR-0007"]},
                subject_type="system",
                subject_id="SYS-9",
                requested_by="governor-1",
                reason="controlled recovery",
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "circuit-breaker-active")
        self.assertEqual(breaker_service.requests[-1].allow_active_breaker_refs, ())

    def test_public_evaluate_action_does_not_expose_breaker_bypass_parameter(self) -> None:
        repository = InMemoryProtectedActionRepository(
            [_rule("execute-high-risk-recovery", protection_level=ProtectionLevel.GOVERNED, block_mode=ProtectedActionBlockMode.GOVERNANCE_REVIEW, extra_approval_required=True, double_confirm_required=True)]
        )
        service = ProtectedActionService(
            repository,
            FakeApprovalService(allowed=True, status=ApprovalStatus.APPROVED),
            circuit_breaker_service=FakeCircuitBreakerService(),
        )

        with self.assertRaises(TypeError):
            service.evaluate_action(
                ProtectedActionRequest(
                    action_type="execute-high-risk-recovery",
                    subject_type="system",
                    subject_id="SYS-9",
                    requested_by="governor-1",
                    reason="controlled recovery",
                ),
                capabilities=(GovernanceCapability.INITIATE,),
                _allow_active_breaker_refs=("CBR-0007",),
            )

        with self.assertRaises(AttributeError):
            getattr(service, "_evaluate_action")


if __name__ == "__main__":
    unittest.main()
