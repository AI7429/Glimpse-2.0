from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from src.domain.control.models import (
    CircuitBreakerExecutionRequest,
    ProtectedActionRequest,
    RecoveryCheckRequest,
    RecoveryCheckResult,
    RecoveryFreezeRecord,
    RecoveryFreezeRecordDraft,
    RecoveryFreezeStatus,
    RecoveryUnlockRequest,
    RecoveryUnlockResult,
    RecoveryUnlockTargetState,
    RollbackExecutionRequest,
    RollbackExecutionResult,
    RollbackExecutionStatus,
    RollbackRecord,
    RollbackRecordDraft,
    RollbackValidationStatus,
)
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus


class RollbackRecoveryRepository(Protocol):
    def create_rollback_record(self, draft: RollbackRecordDraft) -> RollbackRecord:
        ...

    def get_latest_rollback_record(self, *, subject_type: str, subject_id: str) -> RollbackRecord | None:
        ...

    def create_freeze_record(self, draft: RecoveryFreezeRecordDraft) -> RecoveryFreezeRecord:
        ...

    def get_active_freeze_record(self, *, subject_type: str, subject_id: str) -> RecoveryFreezeRecord | None:
        ...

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
        ...


class CircuitBreakerRecordRepository(Protocol):
    def get_record_by_breaker_ref(self, breaker_ref: str):
        ...


class ProtectedActionServicePort(Protocol):
    def evaluate_action(
        self,
        action: ProtectedActionRequest,
        *,
        capabilities=(),
    ):
        ...


class CircuitBreakerExecutionServicePort(Protocol):
    def evaluate_execution(self, request: CircuitBreakerExecutionRequest):
        ...


class RollbackCoordinator:
    def __init__(self, repository: RollbackRecoveryRepository, *, strategy_gateway=None) -> None:
        self.repository = repository
        self.strategy_gateway = strategy_gateway

    def execute(self, request: RollbackExecutionRequest) -> RollbackExecutionResult:
        normalized = self._normalize_execution_request(request)
        try:
            target_state = self._resolve_target_state(normalized)
            self._execute_target_rollback(normalized, target_state)
            record = self.repository.create_rollback_record(
                RollbackRecordDraft(
                    breaker_ref=normalized.breaker_ref,
                    subject_type=normalized.subject_type,
                    subject_id=normalized.subject_id,
                    rollback_level=normalized.rollback_level,
                    target_state_or_version=target_state,
                    requested_by=normalized.requested_by,
                    requested_at=normalized.requested_at,
                    executed_by=normalized.requested_by,
                    executed_at=normalized.requested_at,
                    reason=normalized.reason,
                    execution_status=RollbackExecutionStatus.COMPLETED,
                    validation_status=RollbackValidationStatus.PASSED,
                    validation_result="rollback-validated",
                    recovery_requirements=normalized.recovery_requirements,
                    decision_basis=normalized.decision_basis,
                )
            )
            return RollbackExecutionResult(record=record)
        except Exception as exc:
            failure_reason = str(exc) or exc.__class__.__name__
            target_state = normalized.target_state_contract or "unresolved-target"
            record = self.repository.create_rollback_record(
                RollbackRecordDraft(
                    breaker_ref=normalized.breaker_ref,
                    subject_type=normalized.subject_type,
                    subject_id=normalized.subject_id,
                    rollback_level=normalized.rollback_level,
                    target_state_or_version=target_state,
                    requested_by=normalized.requested_by,
                    requested_at=normalized.requested_at,
                    executed_by=normalized.requested_by,
                    executed_at=normalized.requested_at,
                    reason=normalized.reason,
                    execution_status=RollbackExecutionStatus.PARTIAL_FAILURE,
                    validation_status=RollbackValidationStatus.FAILED,
                    validation_result="rollback-failed",
                    recovery_requirements=normalized.recovery_requirements,
                    decision_basis=normalized.decision_basis,
                    failure_reason=failure_reason,
                )
            )
            freeze = self.repository.create_freeze_record(
                RecoveryFreezeRecordDraft(
                    breaker_ref=normalized.breaker_ref,
                    rollback_ref=record.rollback_no,
                    subject_type=normalized.subject_type,
                    subject_id=normalized.subject_id,
                    freeze_reason=failure_reason,
                    created_by="system",
                    created_at=normalized.requested_at,
                )
            )
            return RollbackExecutionResult(record=record, freeze_record=freeze)

    def _normalize_execution_request(self, request: RollbackExecutionRequest) -> RollbackExecutionRequest:
        return replace(
            request,
            breaker_ref=_required_text(request.breaker_ref, "breaker_ref"),
            subject_type=_required_text(request.subject_type, "subject_type"),
            subject_id=_required_text(request.subject_id, "subject_id"),
            requested_by=_required_text(request.requested_by, "requested_by"),
            requested_at=request.requested_at or _utc_now(),
            reason=_required_text(request.reason, "reason"),
        )

    def _resolve_target_state(self, request: RollbackExecutionRequest) -> str:
        if request.rollback_level.value != "strategy":
            target_state = request.target_state_contract or request.decision_basis.get("target_state_or_version")
            if not isinstance(target_state, str) or not target_state.strip():
                raise ValueError("rollback-target-unresolved")
            return target_state.strip()
        if self.strategy_gateway is None:
            raise LookupError("strategy-rollback-gateway-missing")
        history = list(self.strategy_gateway.list_history(request.subject_id))
        for entry in reversed(history):
            if not entry.blocked:
                return entry.from_status.value
        raise LookupError("strategy-rollback-target-unresolved")

    def _execute_target_rollback(self, request: RollbackExecutionRequest, target_state: str) -> None:
        if request.rollback_level.value != "strategy":
            return
        target_status = StrategyCardStatus(target_state)
        card = self.strategy_gateway.get_detail(request.subject_id)
        if hasattr(self.strategy_gateway, "rollback_to"):
            self.strategy_gateway.rollback_to(
                request.subject_id,
                to_status=target_status,
                reason=f"rollback:{request.reason}",
                changed_by=request.requested_by,
            )
            return
        basis = card.last_transition_basis or card.latest_result_evidence or StrategyCardEvidence(
            source_type="rollback",
            source_ref=request.breaker_ref,
            summary=request.reason,
        )
        result = self.strategy_gateway.transition(
            request.subject_id,
            to_status=target_status,
            reason=f"rollback:{request.reason}",
            basis=basis,
            changed_by=request.requested_by,
        )
        if hasattr(result, "allowed") and not result.allowed:
            raise RuntimeError(result.blocking_reason or "strategy-rollback-blocked")


class RecoveryService:
    def __init__(
        self,
        repository: RollbackRecoveryRepository,
        circuit_breaker_repository: CircuitBreakerRecordRepository,
        *,
        protected_action_service: ProtectedActionServicePort | None = None,
        circuit_breaker_service: CircuitBreakerExecutionServicePort | None = None,
    ) -> None:
        self.repository = repository
        self.circuit_breaker_repository = circuit_breaker_repository
        self.protected_action_service = protected_action_service
        self.circuit_breaker_service = circuit_breaker_service

    def request_unlock(
        self,
        request: RecoveryUnlockRequest,
        *,
        capabilities=(),
    ) -> RecoveryUnlockResult:
        normalized = self._normalize_unlock_request(request)
        active = self.repository.get_active_freeze_record(
            subject_type=normalized.subject_type,
            subject_id=normalized.subject_id,
        )
        if active is None or active.freeze_no != normalized.freeze_ref:
            return RecoveryUnlockResult(allowed=False, blocking_reason="freeze-not-active")
        if not normalized.manual_conclusion:
            return RecoveryUnlockResult(allowed=False, blocking_reason="manual-conclusion-required", freeze_ref=active.freeze_no)
        if not normalized.responsibility_owner:
            return RecoveryUnlockResult(allowed=False, blocking_reason="responsibility-owner-required", freeze_ref=active.freeze_no)
        if not normalized.unlock_evidence:
            return RecoveryUnlockResult(allowed=False, blocking_reason="unlock-evidence-required", freeze_ref=active.freeze_no)
        target_state = self._unlock_target_state(normalized.unlock_target_state)
        if target_state is None:
            return RecoveryUnlockResult(allowed=False, blocking_reason="invalid-unlock-target-state", freeze_ref=active.freeze_no)

        audit_ref = None
        approval_ref = None
        if normalized.is_high_risk and self.protected_action_service is not None:
            breaker_result = self._evaluate_governance_breaker_gate(
                action_type=normalized.governance_action_type,
                subject_type=normalized.subject_type,
                subject_id=normalized.subject_id,
                requested_by=normalized.requested_by,
                requested_at=normalized.requested_at,
                action_payload={
                    "freeze_ref": normalized.freeze_ref,
                    "unlock_target_state": target_state.value,
                },
                allow_active_breaker_refs=(active.breaker_ref,),
            )
            if breaker_result is not None:
                return RecoveryUnlockResult(
                    allowed=False,
                    blocking_reason=breaker_result.blocking_reason,
                    freeze_ref=active.freeze_no,
                )
            protected_result = self.protected_action_service.evaluate_action(
                ProtectedActionRequest(
                    action_type=normalized.governance_action_type,
                    action_payload={
                        "freeze_ref": normalized.freeze_ref,
                        "unlock_target_state": target_state.value,
                    },
                    subject_type=normalized.subject_type,
                    subject_id=normalized.subject_id,
                    requested_by=normalized.requested_by,
                    requested_at=normalized.requested_at,
                    reason=normalized.reason,
                ),
                capabilities=capabilities,
            )
            audit_ref = getattr(protected_result, "audit_ref", None)
            approval_ref = getattr(protected_result, "approval_ref", None)
            if not protected_result.allowed:
                return RecoveryUnlockResult(
                    allowed=False,
                    blocking_reason=protected_result.blocking_reason,
                    freeze_ref=active.freeze_no,
                    audit_ref=audit_ref,
                    approval_ref=approval_ref,
                )

        updated = self.repository.release_freeze_record(
            active.freeze_no,
            released_by=normalized.requested_by,
            released_at=normalized.requested_at,
            manual_conclusion=normalized.manual_conclusion,
            responsibility_owner=normalized.responsibility_owner,
            unlock_evidence=normalized.unlock_evidence,
            unlock_target_state=target_state,
            governance_audit_ref=audit_ref,
            approval_ref=approval_ref,
        )
        return RecoveryUnlockResult(
            allowed=True,
            blocking_reason=None,
            freeze_ref=updated.freeze_no,
            audit_ref=audit_ref,
            approval_ref=approval_ref,
            unlock_target_state=target_state,
            freeze_record=updated,
        )

    def evaluate_recovery(
        self,
        request: RecoveryCheckRequest,
        *,
        capabilities=(),
    ) -> RecoveryCheckResult:
        normalized = self._normalize_recovery_check_request(request)
        rollback_record = self.repository.get_latest_rollback_record(
            subject_type=normalized.subject_type,
            subject_id=normalized.subject_id,
        )
        if rollback_record is None:
            return RecoveryCheckResult(allowed=False, blocking_reason="rollback-record-required")
        active_freeze = self.repository.get_active_freeze_record(
            subject_type=normalized.subject_type,
            subject_id=normalized.subject_id,
        )
        if active_freeze is not None:
            return RecoveryCheckResult(
                allowed=False,
                blocking_reason="recovery-freeze-active",
                rollback_ref=rollback_record.rollback_no,
                freeze_ref=active_freeze.freeze_no,
            )
        if rollback_record.execution_status != RollbackExecutionStatus.COMPLETED or rollback_record.validation_status != RollbackValidationStatus.PASSED:
            return RecoveryCheckResult(
                allowed=False,
                blocking_reason="rollback-validation-failed",
                rollback_ref=rollback_record.rollback_no,
            )

        if normalized.breaker_ref != rollback_record.breaker_ref:
            return RecoveryCheckResult(
                allowed=False,
                blocking_reason="recovery-breaker-ref-mismatch",
                rollback_ref=rollback_record.rollback_no,
            )

        breaker_record = self.circuit_breaker_repository.get_record_by_breaker_ref(normalized.breaker_ref)
        if (
            breaker_record is None
            or getattr(breaker_record, "breaker_no", None) != rollback_record.breaker_ref
            or getattr(breaker_record, "subject_type", None) != rollback_record.subject_type
            or getattr(breaker_record, "subject_id", None) != rollback_record.subject_id
        ):
            return RecoveryCheckResult(
                allowed=False,
                blocking_reason="recovery-breaker-ref-mismatch",
                rollback_ref=rollback_record.rollback_no,
            )
        required = tuple(
            breaker_record.recovery_requirements if breaker_record is not None else rollback_record.recovery_requirements
        )
        missing_requirements = tuple(
            requirement
            for requirement in required
            if requirement not in normalized.completed_requirements
        )
        if missing_requirements:
            return RecoveryCheckResult(
                allowed=False,
                blocking_reason="recovery-requirements-missing",
                rollback_ref=rollback_record.rollback_no,
                missing_requirements=missing_requirements,
            )

        audit_ref = None
        approval_ref = None
        if normalized.is_high_risk and self.protected_action_service is not None:
            breaker_result = self._evaluate_governance_breaker_gate(
                action_type=normalized.governance_action_type,
                subject_type=normalized.subject_type,
                subject_id=normalized.subject_id,
                requested_by=normalized.requested_by,
                requested_at=normalized.requested_at,
                action_payload={
                    "completed_requirements": list(normalized.completed_requirements),
                },
                allow_active_breaker_refs=(rollback_record.breaker_ref,),
            )
            if breaker_result is not None:
                return RecoveryCheckResult(
                    allowed=False,
                    blocking_reason=breaker_result.blocking_reason,
                    rollback_ref=rollback_record.rollback_no,
                )
            protected_result = self.protected_action_service.evaluate_action(
                ProtectedActionRequest(
                    action_type=normalized.governance_action_type,
                    action_payload={
                        "completed_requirements": list(normalized.completed_requirements),
                    },
                    subject_type=normalized.subject_type,
                    subject_id=normalized.subject_id,
                    requested_by=normalized.requested_by,
                    requested_at=normalized.requested_at,
                    reason=normalized.reason or "recovery-readiness",
                ),
                capabilities=capabilities,
            )
            audit_ref = getattr(protected_result, "audit_ref", None)
            approval_ref = getattr(protected_result, "approval_ref", None)
            if not protected_result.allowed:
                return RecoveryCheckResult(
                    allowed=False,
                    blocking_reason=protected_result.blocking_reason,
                    rollback_ref=rollback_record.rollback_no,
                    audit_ref=audit_ref,
                    approval_ref=approval_ref,
                )

        return RecoveryCheckResult(
            allowed=True,
            blocking_reason=None,
            rollback_ref=rollback_record.rollback_no,
            audit_ref=audit_ref,
            approval_ref=approval_ref,
        )

    def _normalize_unlock_request(self, request: RecoveryUnlockRequest) -> RecoveryUnlockRequest:
        return replace(
            request,
            subject_type=_required_text(request.subject_type, "subject_type"),
            subject_id=_required_text(request.subject_id, "subject_id"),
            freeze_ref=_required_text(request.freeze_ref, "freeze_ref"),
            requested_by=_required_text(request.requested_by, "requested_by"),
            requested_at=request.requested_at or _utc_now(),
            reason=_required_text(request.reason, "reason"),
            manual_conclusion=request.manual_conclusion.strip(),
            responsibility_owner=request.responsibility_owner.strip(),
            unlock_evidence=request.unlock_evidence.strip(),
        )

    def _normalize_recovery_check_request(self, request: RecoveryCheckRequest) -> RecoveryCheckRequest:
        return replace(
            request,
            breaker_ref=_required_text(request.breaker_ref, "breaker_ref"),
            subject_type=_required_text(request.subject_type, "subject_type"),
            subject_id=_required_text(request.subject_id, "subject_id"),
            requested_by=_required_text(request.requested_by, "requested_by"),
            requested_at=request.requested_at or _utc_now(),
        )

    def _unlock_target_state(
        self,
        value: RecoveryUnlockTargetState | str | None,
    ) -> RecoveryUnlockTargetState | None:
        if isinstance(value, RecoveryUnlockTargetState):
            return value
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            return RecoveryUnlockTargetState(value.strip())
        except ValueError:
            return None

    def _evaluate_governance_breaker_gate(
        self,
        *,
        action_type: str,
        subject_type: str,
        subject_id: str,
        requested_by: str,
        requested_at: datetime,
        action_payload: dict[str, object],
        allow_active_breaker_refs: tuple[str, ...],
    ):
        if self.circuit_breaker_service is None:
            return None
        gate_result = self.circuit_breaker_service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type=action_type,
                subject_type=subject_type,
                subject_id=subject_id,
                requested_by=requested_by,
                requested_at=requested_at,
                action_payload=action_payload,
                is_high_risk=True,
                allow_active_breaker_refs=allow_active_breaker_refs,
            )
        )
        if gate_result.allowed:
            return None
        return gate_result


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)