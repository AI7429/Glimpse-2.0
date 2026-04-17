from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from src.domain.approval import ApprovalAction, ApprovalContextEvent, ApprovalService, ApprovalStatus
from src.domain.control.models import (
    CircuitBreakerExecutionRequest,
    CircuitBreakerGateResult,
    GovernanceCapability,
    ProtectedActionAuditDraft,
    ProtectedActionAuditEvent,
    ProtectedActionBlockMode,
    ProtectedActionCheckResult,
    ProtectedActionDetail,
    ProtectedActionRequest,
    ProtectedActionRule,
)


class ProtectedActionRepository(Protocol):
    def get_active_rule(self, action_type: str) -> ProtectedActionRule | None:
        ...

    def list_active_rules(self) -> list[ProtectedActionRule]:
        ...

    def record_audit(self, draft: ProtectedActionAuditDraft):
        ...

    def get_action_detail(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
    ) -> ProtectedActionDetail:
        ...


class CircuitBreakerServicePort(Protocol):
    def evaluate_execution(self, request: CircuitBreakerExecutionRequest) -> CircuitBreakerGateResult:
        ...


class ProtectedActionService:
    def __init__(
        self,
        repository: ProtectedActionRepository,
        approval_service: ApprovalService,
        circuit_breaker_service: CircuitBreakerServicePort | None = None,
    ) -> None:
        self.repository = repository
        self.approval_service = approval_service
        self.circuit_breaker_service = circuit_breaker_service

    def evaluate_action(
        self,
        action: ProtectedActionRequest,
        *,
        capabilities: tuple[GovernanceCapability | str, ...] = (),
    ) -> ProtectedActionCheckResult:
        normalized_action = self._normalize_action(action)
        rule = self.repository.get_active_rule(normalized_action.action_type)
        if rule is None:
            return ProtectedActionCheckResult(allowed=True, blocking_reason=None)

        breaker_result = self._evaluate_circuit_breaker(
            normalized_action,
        )
        if breaker_result is not None:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    event_type=ProtectedActionAuditEvent.BLOCKED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    metadata={
                        "blocking_reason": breaker_result.blocking_reason,
                        "breaker_ref": breaker_result.breaker_ref,
                        "blocked_scope": breaker_result.blocked_scope.value
                        if breaker_result.blocked_scope is not None
                        else None,
                        "severity": breaker_result.severity.value
                        if breaker_result.severity is not None
                        else None,
                        "rollback_level": breaker_result.rollback_level.value
                        if breaker_result.rollback_level is not None
                        else None,
                        "recovery_requirements": list(breaker_result.recovery_requirements),
                        "decision_basis": breaker_result.decision_basis,
                    },
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason=breaker_result.blocking_reason,
                required_capabilities=self._required_capabilities(rule),
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                breaker_ref=breaker_result.breaker_ref,
                blocked_scope=breaker_result.blocked_scope,
                severity=breaker_result.severity,
                rollback_level=breaker_result.rollback_level,
                recovery_requirements=breaker_result.recovery_requirements,
                decision_basis=breaker_result.decision_basis,
                rule=rule,
            )

        capability_set = _normalize_capabilities(capabilities)
        required_capabilities = self._required_capabilities(rule)
        if GovernanceCapability.INITIATE not in capability_set:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    event_type=ProtectedActionAuditEvent.CAPABILITY_DENIED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    metadata={"required_capabilities": [cap.value for cap in required_capabilities]},
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-initiate-required",
                required_capabilities=required_capabilities,
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                rule=rule,
            )

        if rule.block_mode == ProtectedActionBlockMode.FORBID:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    event_type=ProtectedActionAuditEvent.BLOCKED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    metadata={"blocking_reason": "protected-action-forbidden"},
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-forbidden",
                required_capabilities=required_capabilities,
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                rule=rule,
            )

        approval_action = self._approval_action_for(normalized_action)
        approval_result = self.approval_service.evaluate_action(
            approval_action,
            request_type="protected-action-governance",
        )
        approval_ref = approval_result.audit_ref
        if not approval_result.allowed:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    approval_no=approval_ref,
                    metadata={
                        "required_capabilities": [cap.value for cap in required_capabilities],
                        "approval_blocking_reason": approval_result.blocking_reason,
                    },
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-approval-required",
                required_capabilities=required_capabilities,
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                approval_ref=approval_ref,
                rule=rule,
            )

        if rule.double_confirm_required:
            confirmed_audit = self._find_matching_confirmation(
                normalized_action,
                approval_no=approval_ref,
            )
            if confirmed_audit is not None:
                audit = self.repository.record_audit(
                    ProtectedActionAuditDraft(
                        action_type=normalized_action.action_type,
                        subject_type=normalized_action.subject_type,
                        subject_id=normalized_action.subject_id,
                        actor=normalized_action.requested_by,
                        event_type=ProtectedActionAuditEvent.AUTHORIZED,
                        reason=normalized_action.reason,
                        protection_level=rule.protection_level,
                        action_payload=normalized_action.action_payload,
                        block_mode=rule.block_mode,
                        approval_no=approval_ref,
                        metadata={
                            "required_capabilities": [cap.value for cap in required_capabilities],
                            "confirmed_audit_ref": confirmed_audit.audit_no,
                        },
                    )
                )
                return ProtectedActionCheckResult(
                    allowed=True,
                    blocking_reason=None,
                    required_capabilities=required_capabilities,
                    double_confirm_required=False,
                    protection_level=rule.protection_level,
                    block_mode=rule.block_mode,
                    audit_ref=audit.audit_no,
                    approval_ref=approval_ref,
                    rule=rule,
                )
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    event_type=ProtectedActionAuditEvent.CONFIRMATION_REQUIRED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    approval_no=approval_ref,
                    metadata={"required_capabilities": [cap.value for cap in required_capabilities]},
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-double-confirmation-required",
                required_capabilities=required_capabilities,
                double_confirm_required=True,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                approval_ref=approval_ref,
                rule=rule,
            )

        audit = self.repository.record_audit(
            ProtectedActionAuditDraft(
                action_type=normalized_action.action_type,
                subject_type=normalized_action.subject_type,
                subject_id=normalized_action.subject_id,
                actor=normalized_action.requested_by,
                event_type=ProtectedActionAuditEvent.AUTHORIZED,
                reason=normalized_action.reason,
                protection_level=rule.protection_level,
                action_payload=normalized_action.action_payload,
                block_mode=rule.block_mode,
                approval_no=approval_ref,
                metadata={"required_capabilities": [cap.value for cap in required_capabilities]},
            )
        )
        return ProtectedActionCheckResult(
            allowed=True,
            blocking_reason=None,
            required_capabilities=required_capabilities,
            double_confirm_required=False,
            protection_level=rule.protection_level,
            block_mode=rule.block_mode,
            audit_ref=audit.audit_no,
            approval_ref=approval_ref,
            rule=rule,
        )

    def confirm_action(
        self,
        action: ProtectedActionRequest,
        *,
        initiator: str,
        confirmer: str,
        capabilities: tuple[GovernanceCapability | str, ...] = (),
        approval_no: str | None = None,
        before_state: dict[str, object] | None = None,
        after_state: dict[str, object] | None = None,
        context_events: tuple[ApprovalContextEvent, ...] = (),
    ) -> ProtectedActionCheckResult:
        normalized_action = self._normalize_action(action)
        normalized_initiator = _required_text(initiator, "initiator")
        rule = self.repository.get_active_rule(normalized_action.action_type)
        if rule is None:
            raise LookupError(f"protected action rule not found: {normalized_action.action_type}")

        capability_set = _normalize_capabilities(capabilities)
        required_capabilities = self._required_capabilities(rule)
        if GovernanceCapability.CONFIRM not in capability_set:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=confirmer,
                    confirmer=confirmer,
                    event_type=ProtectedActionAuditEvent.CAPABILITY_DENIED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    approval_no=approval_no,
                    metadata={"required_capabilities": [cap.value for cap in required_capabilities]},
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-confirm-required",
                required_capabilities=required_capabilities,
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                approval_ref=approval_no,
                rule=rule,
            )

        if normalized_initiator != normalized_action.requested_by:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=confirmer,
                    confirmer=confirmer,
                    event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    approval_no=approval_no,
                    metadata={
                        "expected_initiator": normalized_action.requested_by,
                        "provided_initiator": normalized_initiator,
                    },
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-initiator-mismatch",
                required_capabilities=required_capabilities,
                double_confirm_required=rule.double_confirm_required,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                approval_ref=approval_no,
                rule=rule,
            )

        if rule.double_confirm_required and normalized_action.requested_by == confirmer:
            audit = self.repository.record_audit(
                ProtectedActionAuditDraft(
                    action_type=normalized_action.action_type,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    actor=normalized_action.requested_by,
                    confirmer=confirmer,
                    event_type=ProtectedActionAuditEvent.CONFIRMATION_REJECTED,
                    reason=normalized_action.reason,
                    protection_level=rule.protection_level,
                    action_payload=normalized_action.action_payload,
                    block_mode=rule.block_mode,
                    approval_no=approval_no,
                    metadata={"confirmation_result": "rejected-same-actor"},
                )
            )
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-confirmer-must-differ",
                required_capabilities=required_capabilities,
                double_confirm_required=True,
                protection_level=rule.protection_level,
                block_mode=rule.block_mode,
                audit_ref=audit.audit_no,
                approval_ref=approval_no,
                rule=rule,
            )

        if rule.extra_approval_required:
            if approval_no is None:
                raise ValueError("approval_no is required for protected actions with governance approval")
            approval_detail = self.approval_service.get_request_detail(approval_no)
            binding_error = self._approval_binding_error(normalized_action, approval_detail.request)
            if binding_error is not None:
                audit = self.repository.record_audit(
                    ProtectedActionAuditDraft(
                        action_type=normalized_action.action_type,
                        subject_type=normalized_action.subject_type,
                        subject_id=normalized_action.subject_id,
                        actor=normalized_action.requested_by,
                        confirmer=confirmer,
                        event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                        reason=normalized_action.reason,
                        protection_level=rule.protection_level,
                        action_payload=normalized_action.action_payload,
                        block_mode=rule.block_mode,
                        approval_no=approval_no,
                        metadata={"approval_binding_error": binding_error},
                    )
                )
                return ProtectedActionCheckResult(
                    allowed=False,
                    blocking_reason=binding_error,
                    required_capabilities=required_capabilities,
                    double_confirm_required=rule.double_confirm_required,
                    protection_level=rule.protection_level,
                    block_mode=rule.block_mode,
                    audit_ref=audit.audit_no,
                    approval_ref=approval_no,
                    rule=rule,
                )
            approval_result = self.approval_service.evaluate_action(
                self._approval_action_for(normalized_action),
                request_type="protected-action-governance",
                context_events=context_events,
            )
            current_approval_ref = (
                approval_result.approval_request.approval_no
                if approval_result.approval_request is not None
                else approval_no
            )
            if not approval_result.allowed:
                audit = self.repository.record_audit(
                    ProtectedActionAuditDraft(
                        action_type=normalized_action.action_type,
                        subject_type=normalized_action.subject_type,
                        subject_id=normalized_action.subject_id,
                        actor=normalized_action.requested_by,
                        confirmer=confirmer,
                        event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                        reason=normalized_action.reason,
                        protection_level=rule.protection_level,
                        action_payload=normalized_action.action_payload,
                        block_mode=rule.block_mode,
                        approval_no=current_approval_ref,
                        metadata={
                            "approval_status": approval_detail.request.status.value,
                            "approval_blocking_reason": approval_result.blocking_reason,
                            "requested_approval_no": approval_no,
                            "effective_approval_no": current_approval_ref,
                        },
                    )
                )
                return ProtectedActionCheckResult(
                    allowed=False,
                    blocking_reason=approval_result.blocking_reason
                    or "protected-action-governance-approval-pending",
                    required_capabilities=required_capabilities,
                    double_confirm_required=rule.double_confirm_required,
                    protection_level=rule.protection_level,
                    block_mode=rule.block_mode,
                    audit_ref=audit.audit_no,
                    approval_ref=current_approval_ref,
                    rule=rule,
                )
            if current_approval_ref != approval_no:
                audit = self.repository.record_audit(
                    ProtectedActionAuditDraft(
                        action_type=normalized_action.action_type,
                        subject_type=normalized_action.subject_type,
                        subject_id=normalized_action.subject_id,
                        actor=normalized_action.requested_by,
                        confirmer=confirmer,
                        event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                        reason=normalized_action.reason,
                        protection_level=rule.protection_level,
                        action_payload=normalized_action.action_payload,
                        block_mode=rule.block_mode,
                        approval_no=current_approval_ref,
                        metadata={
                            "approval_binding_error": "protected-action-approval-stale",
                            "requested_approval_no": approval_no,
                            "effective_approval_no": current_approval_ref,
                        },
                    )
                )
                return ProtectedActionCheckResult(
                    allowed=False,
                    blocking_reason="protected-action-approval-stale",
                    required_capabilities=required_capabilities,
                    double_confirm_required=rule.double_confirm_required,
                    protection_level=rule.protection_level,
                    block_mode=rule.block_mode,
                    audit_ref=audit.audit_no,
                    approval_ref=current_approval_ref,
                    rule=rule,
                )
            if approval_detail.request.status != ApprovalStatus.APPROVED:
                audit = self.repository.record_audit(
                    ProtectedActionAuditDraft(
                        action_type=normalized_action.action_type,
                        subject_type=normalized_action.subject_type,
                        subject_id=normalized_action.subject_id,
                        actor=normalized_action.requested_by,
                        confirmer=confirmer,
                        event_type=ProtectedActionAuditEvent.REVIEW_REQUIRED,
                        reason=normalized_action.reason,
                        protection_level=rule.protection_level,
                        action_payload=normalized_action.action_payload,
                        block_mode=rule.block_mode,
                        approval_no=approval_no,
                        metadata={"approval_status": approval_detail.request.status.value},
                    )
                )
                return ProtectedActionCheckResult(
                    allowed=False,
                    blocking_reason="protected-action-governance-approval-pending",
                    required_capabilities=required_capabilities,
                    double_confirm_required=rule.double_confirm_required,
                    protection_level=rule.protection_level,
                    block_mode=rule.block_mode,
                    audit_ref=audit.audit_no,
                    approval_ref=approval_no,
                    rule=rule,
                )

        audit = self.repository.record_audit(
            ProtectedActionAuditDraft(
                action_type=normalized_action.action_type,
                subject_type=normalized_action.subject_type,
                subject_id=normalized_action.subject_id,
                actor=normalized_action.requested_by,
                confirmer=confirmer,
                event_type=ProtectedActionAuditEvent.CONFIRMED if rule.double_confirm_required else ProtectedActionAuditEvent.AUTHORIZED,
                reason=normalized_action.reason,
                protection_level=rule.protection_level,
                action_payload=normalized_action.action_payload,
                block_mode=rule.block_mode,
                approval_no=approval_no,
                metadata={
                    "confirmation_result": "confirmed",
                    "before_state": before_state or {},
                    "after_state": after_state or {},
                },
            )
        )
        return ProtectedActionCheckResult(
            allowed=True,
            blocking_reason=None,
            required_capabilities=required_capabilities,
            double_confirm_required=False,
            protection_level=rule.protection_level,
            block_mode=rule.block_mode,
            audit_ref=audit.audit_no,
            approval_ref=approval_no,
            rule=rule,
        )

    def get_action_detail(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
    ) -> ProtectedActionDetail:
        return self.repository.get_action_detail(
            action_type=action_type,
            subject_type=subject_type,
            subject_id=subject_id,
        )

    def _normalize_action(self, action: ProtectedActionRequest) -> ProtectedActionRequest:
        return replace(
            action,
            action_type=_required_text(action.action_type, "action_type"),
            subject_type=_required_text(action.subject_type, "subject_type"),
            subject_id=_required_text(action.subject_id, "subject_id"),
            requested_by=_required_text(action.requested_by, "requested_by"),
            reason=_required_text(action.reason, "reason"),
            requested_at=action.requested_at or _utc_now(),
        )

    def _approval_action_for(self, action: ProtectedActionRequest) -> ApprovalAction:
        return ApprovalAction(
            action_type=action.action_type,
            action_payload=self._approval_payload_for(action),
            subject_type=action.subject_type,
            subject_id=action.subject_id,
            requested_by=action.requested_by,
            requested_at=action.requested_at,
        )

    def _approval_payload_for(self, action: ProtectedActionRequest) -> dict[str, object]:
        return {
            **action.action_payload,
            "protected_action_reason": action.reason,
            "protected_action": True,
            "protected_action_initiator": action.requested_by,
        }

    def _approval_binding_error(self, action: ProtectedActionRequest, approval_request) -> str | None:
        if approval_request.request_type != "protected-action-governance":
            return "protected-action-approval-binding-mismatch"
        if approval_request.action_type != action.action_type:
            return "protected-action-approval-binding-mismatch"
        if approval_request.subject_type != action.subject_type:
            return "protected-action-approval-binding-mismatch"
        if approval_request.subject_id != action.subject_id:
            return "protected-action-approval-binding-mismatch"
        if approval_request.action_payload != self._approval_payload_for(action):
            return "protected-action-approval-binding-mismatch"
        return None

    def _find_matching_confirmation(
        self,
        action: ProtectedActionRequest,
        *,
        approval_no: str | None,
    ):
        detail = self.repository.get_action_detail(
            action_type=action.action_type,
            subject_type=action.subject_type,
            subject_id=action.subject_id,
        )
        expected_payload = action.action_payload
        for audit in reversed(detail.audits):
            if audit.event_type != ProtectedActionAuditEvent.CONFIRMED:
                continue
            if audit.approval_no != approval_no:
                continue
            if audit.actor != action.requested_by:
                continue
            if audit.action_payload != expected_payload:
                continue
            if audit.metadata.get("confirmation_result") != "confirmed":
                continue
            return audit
        return None

    def _evaluate_circuit_breaker(
        self,
        action: ProtectedActionRequest,
        *,
        allow_active_breaker_refs: tuple[str, ...] = (),
    ) -> CircuitBreakerGateResult | None:
        if self.circuit_breaker_service is None:
            return None
        result = self.circuit_breaker_service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type=action.action_type,
                subject_type=action.subject_type,
                subject_id=action.subject_id,
                requested_by=action.requested_by,
                requested_at=action.requested_at,
                action_payload=action.action_payload,
                is_high_risk=True,
                allow_active_breaker_refs=tuple(
                    _required_text(ref, "allow_active_breaker_refs")
                    for ref in allow_active_breaker_refs
                ),
            )
        )
        if result.allowed:
            return None
        return result

    def _required_capabilities(self, rule: ProtectedActionRule) -> tuple[GovernanceCapability, ...]:
        capabilities = [GovernanceCapability.INITIATE]
        if rule.extra_approval_required:
            capabilities.append(GovernanceCapability.APPROVE)
        if rule.double_confirm_required:
            capabilities.append(GovernanceCapability.CONFIRM)
        return tuple(capabilities)


def _normalize_capabilities(
    capabilities: tuple[GovernanceCapability | str, ...],
) -> set[GovernanceCapability]:
    normalized: set[GovernanceCapability] = set()
    for capability in capabilities:
        if isinstance(capability, GovernanceCapability):
            normalized.add(capability)
        else:
            normalized.add(GovernanceCapability(capability))
    return normalized


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
