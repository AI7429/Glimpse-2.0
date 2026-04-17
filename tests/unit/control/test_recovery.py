from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.control.models import (
    CircuitBreakerGateResult,
    CircuitBreakerRollbackLevel,
    ProtectedActionCheckResult,
    RecoveryCheckRequest,
    RecoveryFreezeRecord,
    RecoveryFreezeStatus,
    RecoveryUnlockRequest,
    RecoveryUnlockTargetState,
    RollbackExecutionRequest,
    RollbackExecutionStatus,
    RollbackRecord,
    RollbackValidationStatus,
)
from src.domain.control.recovery import RecoveryService, RollbackCoordinator
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardRecord, StrategyCardStatus, StrategyTransitionEntry


class InMemoryRecoveryRepository:
    def __init__(self) -> None:
        self.rollback_records: list[RollbackRecord] = []
        self.freeze_records: list[RecoveryFreezeRecord] = []

    def create_rollback_record(self, draft):
        record = RollbackRecord(
            id=f"rollback-id-{len(self.rollback_records) + 1}",
            rollback_no=f"RLB-{len(self.rollback_records) + 1:04d}",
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
        self.rollback_records.append(record)
        return record

    def get_latest_rollback_record(self, *, subject_type: str, subject_id: str):
        matches = [
            record
            for record in self.rollback_records
            if record.subject_type == subject_type and record.subject_id == subject_id
        ]
        return matches[-1] if matches else None

    def list_rollback_records(self, *, subject_type: str, subject_id: str):
        return [
            record
            for record in self.rollback_records
            if record.subject_type == subject_type and record.subject_id == subject_id
        ]

    def create_freeze_record(self, draft):
        record = RecoveryFreezeRecord(
            id=f"freeze-id-{len(self.freeze_records) + 1}",
            freeze_no=f"FRZ-{len(self.freeze_records) + 1:04d}",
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
        self.freeze_records.append(record)
        return record

    def get_active_freeze_record(self, *, subject_type: str, subject_id: str):
        matches = [
            record
            for record in self.freeze_records
            if record.subject_type == subject_type
            and record.subject_id == subject_id
            and record.status == RecoveryFreezeStatus.ACTIVE
        ]
        return matches[-1] if matches else None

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
    ):
        for index, record in enumerate(self.freeze_records):
            if record.freeze_no != freeze_no:
                continue
            updated = replace(
                record,
                status=RecoveryFreezeStatus.RELEASED,
                released_by=released_by,
                released_at=released_at,
                manual_conclusion=manual_conclusion,
                responsibility_owner=responsibility_owner,
                unlock_evidence=unlock_evidence,
                unlock_target_state=unlock_target_state,
                governance_audit_ref=governance_audit_ref,
                approval_ref=approval_ref,
            )
            self.freeze_records[index] = updated
            return updated
        raise LookupError(f"freeze not found: {freeze_no}")


class FakeStrategyGateway:
    def __init__(self, *, card: StrategyCardRecord, history: list[StrategyTransitionEntry], fail_transition: bool = False) -> None:
        self.card = card
        self.history = history
        self.fail_transition = fail_transition
        self.transition_calls: list[tuple[StrategyCardStatus, str]] = []

    def get_detail(self, card_no: str) -> StrategyCardRecord:
        if card_no != self.card.card_no:
            raise LookupError(card_no)
        return self.card

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        if card_no != self.card.card_no:
            raise LookupError(card_no)
        return list(self.history)

    def rollback_to(self, card_no: str, *, to_status: StrategyCardStatus, reason: str, changed_by: str):
        if self.fail_transition:
            raise RuntimeError("transition failed")
        self.transition_calls.append((to_status, reason))
        self.card = replace(
            self.card,
            status=to_status,
            updated_at=_at(10),
            last_transition_at=_at(10),
            last_transition_reason=reason,
            last_transition_by=changed_by,
        )
        return self.card


class FakeCircuitBreakerRepository:
    def __init__(
        self,
        recovery_requirements: tuple[str, ...],
        *,
        breaker_no: str = "CBR-0001",
        subject_type: str = "system",
        subject_id: str = "SYS-1",
    ) -> None:
        self.recovery_requirements = recovery_requirements
        self.breaker_no = breaker_no
        self.subject_type = subject_type
        self.subject_id = subject_id

    def get_record_by_breaker_ref(self, breaker_ref: str):
        return type(
            "BreakerRecord",
            (),
            {
                "breaker_no": self.breaker_no if breaker_ref == self.breaker_no else breaker_ref,
                "subject_type": self.subject_type,
                "subject_id": self.subject_id,
                "recovery_requirements": self.recovery_requirements,
            },
        )()


class FakeProtectedActionService:
    def __init__(self, result: ProtectedActionCheckResult) -> None:
        self.result = result
        self.calls = []

    def evaluate_action(self, action, *, capabilities=()):
        self.calls.append((action, capabilities))
        return self.result


class FakeCircuitBreakerExecutionService:
    def __init__(self, result: CircuitBreakerGateResult | None = None) -> None:
        self.result = result or CircuitBreakerGateResult(allowed=True, blocking_reason=None)
        self.requests = []

    def evaluate_execution(self, request):
        self.requests.append(request)
        return self.result


class FakeBreakerAwareProtectedActionService:
    def __init__(self) -> None:
        self.calls = []

    def evaluate_action(self, action, *, capabilities=()):
        self.calls.append((action, capabilities))
        return ProtectedActionCheckResult(
            allowed=False,
            blocking_reason="protected-action-governance-approval-required",
            audit_ref="PAA-0009",
            approval_ref="APR-0009",
        )


class RollbackCoordinatorUnitTests(unittest.TestCase):
    def test_strategy_rollback_uses_last_stable_status_from_history(self) -> None:
        repository = InMemoryRecoveryRepository()
        strategy_gateway = FakeStrategyGateway(
            card=_strategy_card(status=StrategyCardStatus.SCALE),
            history=[
                _history_entry(StrategyCardStatus.OBSERVE, StrategyCardStatus.RETAIN, minute=1),
                _history_entry(StrategyCardStatus.RETAIN, StrategyCardStatus.SCALE, minute=2),
            ],
        )
        service = RollbackCoordinator(repository, strategy_gateway=strategy_gateway)

        result = service.execute(
            RollbackExecutionRequest(
                breaker_ref="CBR-0001",
                subject_type="strategy",
                subject_id="STR-0001",
                rollback_level=CircuitBreakerRollbackLevel.STRATEGY,
                requested_by="governor-1",
                requested_at=_at(3),
                reason="major risk recovery",
                recovery_requirements=("review-risk",),
            )
        )

        self.assertEqual(result.record.execution_status, RollbackExecutionStatus.COMPLETED)
        self.assertEqual(result.record.target_state_or_version, "retain")
        self.assertEqual(strategy_gateway.card.status, StrategyCardStatus.RETAIN)
        self.assertEqual(strategy_gateway.transition_calls[-1][0], StrategyCardStatus.RETAIN)
        self.assertIsNone(result.freeze_record)

    def test_failed_rollback_creates_partial_failure_and_freeze(self) -> None:
        repository = InMemoryRecoveryRepository()
        strategy_gateway = FakeStrategyGateway(
            card=_strategy_card(status=StrategyCardStatus.SCALE),
            history=[_history_entry(StrategyCardStatus.RETAIN, StrategyCardStatus.SCALE, minute=2)],
            fail_transition=True,
        )
        service = RollbackCoordinator(repository, strategy_gateway=strategy_gateway)

        result = service.execute(
            RollbackExecutionRequest(
                breaker_ref="CBR-0002",
                subject_type="strategy",
                subject_id="STR-0001",
                rollback_level=CircuitBreakerRollbackLevel.STRATEGY,
                requested_by="governor-1",
                requested_at=_at(4),
                reason="rollback failed",
            )
        )

        self.assertEqual(result.record.execution_status, RollbackExecutionStatus.PARTIAL_FAILURE)
        self.assertEqual(result.record.validation_status, RollbackValidationStatus.FAILED)
        self.assertEqual(result.freeze_record.status, RecoveryFreezeStatus.ACTIVE)
        self.assertEqual(result.freeze_record.rollback_ref, result.record.rollback_no)


class RecoveryServiceUnitTests(unittest.TestCase):
    def test_unlock_rejects_missing_manual_disposition_fields(self) -> None:
        repository = InMemoryRecoveryRepository()
        freeze = repository.create_freeze_record(
            _freeze_draft(rollback_ref="RLB-0001")
        )
        service = RecoveryService(repository, FakeCircuitBreakerRepository(("review-risk",)))

        result = service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(5),
                reason="manual release",
                manual_conclusion="",
                responsibility_owner="ops-lead",
                unlock_evidence="ticket-1",
                unlock_target_state=RecoveryUnlockTargetState.MANUAL_CONTROL,
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "manual-conclusion-required")
        self.assertEqual(repository.get_active_freeze_record(subject_type="system", subject_id="SYS-1").status, RecoveryFreezeStatus.ACTIVE)

    def test_unlock_rejects_invalid_target_state(self) -> None:
        repository = InMemoryRecoveryRepository()
        freeze = repository.create_freeze_record(
            _freeze_draft(rollback_ref="RLB-0001")
        )
        service = RecoveryService(repository, FakeCircuitBreakerRepository(("review-risk",)))

        result = service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(5),
                reason="manual release",
                manual_conclusion="operator took control",
                responsibility_owner="ops-lead",
                unlock_evidence="ticket-1",
                unlock_target_state="resume-normal",
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "invalid-unlock-target-state")

    def test_high_risk_unlock_runs_through_protected_action_boundary(self) -> None:
        repository = InMemoryRecoveryRepository()
        freeze = repository.create_freeze_record(
            _freeze_draft(rollback_ref="RLB-0001")
        )
        protected_action_service = FakeProtectedActionService(
            ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-approval-required",
                audit_ref="PAA-0001",
                approval_ref="APR-0042",
            )
        )
        service = RecoveryService(
            repository,
            FakeCircuitBreakerRepository(("review-risk",)),
            protected_action_service=protected_action_service,
            circuit_breaker_service=FakeCircuitBreakerExecutionService(),
        )

        result = service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(6),
                reason="high risk unlock",
                manual_conclusion="operator took control",
                responsibility_owner="ops-lead",
                unlock_evidence="ticket-2",
                unlock_target_state=RecoveryUnlockTargetState.MANUAL_CONTROL,
                is_high_risk=True,
            ),
            capabilities=("governance_initiate",),
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(result.approval_ref, "APR-0042")
        self.assertEqual(len(protected_action_service.calls), 1)
        self.assertEqual(repository.get_active_freeze_record(subject_type="system", subject_id="SYS-1").status, RecoveryFreezeStatus.ACTIVE)

    def test_recovery_rejects_breaker_ref_mismatch_against_latest_rollback(self) -> None:
        repository = InMemoryRecoveryRepository()
        repository.create_rollback_record(
            _rollback_draft(
                recovery_requirements=("review-risk", "confirm-owner"),
            )
        )
        service = RecoveryService(
            repository,
            FakeCircuitBreakerRepository(
                ("review-risk",),
                breaker_no="CBR-9999",
            ),
        )

        result = service.evaluate_recovery(
            RecoveryCheckRequest(
                breaker_ref="CBR-9999",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                requested_at=_at(7),
                completed_requirements=("review-risk", "confirm-owner"),
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "recovery-breaker-ref-mismatch")

    def test_high_risk_unlock_passes_breaker_bypass_context_to_governance_boundary(self) -> None:
        repository = InMemoryRecoveryRepository()
        freeze = repository.create_freeze_record(_freeze_draft(rollback_ref="RLB-0001"))
        protected_action_service = FakeBreakerAwareProtectedActionService()
        service = RecoveryService(
            repository,
            FakeCircuitBreakerRepository(("review-risk",), breaker_no="CBR-0001"),
            protected_action_service=protected_action_service,
            circuit_breaker_service=FakeCircuitBreakerExecutionService(),
        )

        result = service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(6),
                reason="high risk unlock",
                manual_conclusion="operator took control",
                responsibility_owner="ops-lead",
                unlock_evidence="ticket-2",
                unlock_target_state=RecoveryUnlockTargetState.MANUAL_CONTROL,
                is_high_risk=True,
            ),
            capabilities=("governance_initiate",),
        )

        action, _ = protected_action_service.calls[-1]
        self.assertNotIn("allow_active_breaker_refs", action.action_payload)
        self.assertEqual(service.circuit_breaker_service.requests[-1].allow_active_breaker_refs, ("CBR-0001",))
        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "protected-action-governance-approval-required")

    def test_recovery_is_blocked_when_requirements_are_missing(self) -> None:
        repository = InMemoryRecoveryRepository()
        repository.create_rollback_record(
            _rollback_draft(
                execution_status=RollbackExecutionStatus.COMPLETED,
                validation_status=RollbackValidationStatus.PASSED,
                recovery_requirements=("review-risk", "confirm-owner"),
            )
        )
        service = RecoveryService(repository, FakeCircuitBreakerRepository(("review-risk", "confirm-owner")))

        result = service.evaluate_recovery(
            RecoveryCheckRequest(
                breaker_ref="CBR-0001",
                subject_type="system",
                subject_id="SYS-1",
                requested_by="governor-1",
                requested_at=_at(7),
                completed_requirements=("review-risk",),
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "recovery-requirements-missing")
        self.assertEqual(result.missing_requirements, ("confirm-owner",))


def _strategy_card(*, status: StrategyCardStatus) -> StrategyCardRecord:
    basis = StrategyCardEvidence(
        source_type="review",
        source_ref="EV-1",
        summary="stable basis",
        thirty_day_win_rate=0.7,
        thirty_day_profit_contribution=1200.0,
    )
    return StrategyCardRecord(
        id="card-id-1",
        card_no="STR-0001",
        track="growth",
        platforms=("youtube",),
        frontstage_roles=("host",),
        content_format="video",
        revenue_path="ads",
        known_risks=("volatility",),
        latest_result_evidence=basis,
        status=status,
        created_by="operator-1",
        created_at=_at(0),
        updated_at=_at(0),
        last_transition_at=_at(0),
        last_transition_reason="created",
        last_transition_basis=basis,
        last_transition_by="operator-1",
    )


def _history_entry(from_status: StrategyCardStatus, to_status: StrategyCardStatus, *, minute: int) -> StrategyTransitionEntry:
    return StrategyTransitionEntry(
        from_status=from_status,
        to_status=to_status,
        reason="transition",
        basis=StrategyCardEvidence(
            source_type="review",
            source_ref=f"EV-{minute}",
            summary="history basis",
            thirty_day_win_rate=0.6,
            thirty_day_profit_contribution=900.0,
        ),
        changed_by="operator-1",
        changed_at=_at(minute),
        blocked=False,
    )


def _rollback_draft(
    *,
    execution_status: RollbackExecutionStatus = RollbackExecutionStatus.COMPLETED,
    validation_status: RollbackValidationStatus = RollbackValidationStatus.PASSED,
    recovery_requirements: tuple[str, ...] = (),
):
    return type(
        "RollbackDraft",
        (),
        {
            "breaker_ref": "CBR-0001",
            "subject_type": "system",
            "subject_id": "SYS-1",
            "rollback_level": CircuitBreakerRollbackLevel.SYSTEM,
            "target_state_or_version": "manual-control",
            "requested_by": "governor-1",
            "requested_at": _at(1),
            "executed_by": "governor-1",
            "executed_at": _at(1),
            "reason": "rollback",
            "execution_status": execution_status,
            "validation_status": validation_status,
            "validation_result": "validated",
            "recovery_requirements": recovery_requirements,
            "decision_basis": {},
            "failure_reason": None,
        },
    )()


def _freeze_draft(*, rollback_ref: str):
    return type(
        "FreezeDraft",
        (),
        {
            "breaker_ref": "CBR-0001",
            "rollback_ref": rollback_ref,
            "subject_type": "system",
            "subject_id": "SYS-1",
            "freeze_reason": "partial rollback failure",
            "status": RecoveryFreezeStatus.ACTIVE,
            "created_by": "system",
            "created_at": _at(2),
            "released_by": None,
            "released_at": None,
            "manual_conclusion": None,
            "responsibility_owner": None,
            "unlock_evidence": None,
            "unlock_target_state": None,
            "governance_audit_ref": None,
            "approval_ref": None,
        },
    )()


def _at(minute: int) -> datetime:
    return datetime(2026, 4, 17, 0, minute, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()