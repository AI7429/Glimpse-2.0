from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.approval import ApprovalService
from src.domain.control import CircuitBreakerService, GovernanceCapability, ProtectedActionService
from src.domain.control.models import (
    CircuitBreakerEvaluationSnapshot,
    CircuitBreakerRollbackLevel,
    RecoveryCheckRequest,
    RecoveryFreezeStatus,
    RecoveryUnlockRequest,
    RecoveryUnlockTargetState,
    RollbackExecutionRequest,
    RollbackExecutionStatus,
)
from src.domain.control.recovery import RecoveryService, RollbackCoordinator
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus
from src.domain.strategy.service import StrategyCardService
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository
from src.infrastructure.persistence.control.repository import CircuitBreakerRepository, ControlRecoveryRepository, ProtectedActionRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository


class RollbackRecoveryIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.approval_repository = ApprovalRequestRepository(self.connection)
        self.protected_action_repository = ProtectedActionRepository(self.connection)
        self.circuit_breaker_repository = CircuitBreakerRepository(self.connection)
        self.control_repository = ControlRecoveryRepository(self.connection)
        self.strategy_repository = StrategyCardRepository(self.connection)
        self.protected_action_repository.initialize_schema()
        self.control_repository.initialize_schema()
        self.strategy_repository.initialize_schema()
        self.approval_service = ApprovalService(self.approval_repository)
        self.circuit_breaker_service = CircuitBreakerService(self.circuit_breaker_repository)
        self.protected_action_service = ProtectedActionService(
            self.protected_action_repository,
            self.approval_service,
            circuit_breaker_service=self.circuit_breaker_service,
        )
        self.recovery_protected_action_service = ProtectedActionService(
            self.protected_action_repository,
            self.approval_service,
        )
        self.strategy_service = StrategyCardService(self.strategy_repository)
        self.rollback_coordinator = RollbackCoordinator(self.control_repository, strategy_gateway=self.strategy_service)
        self.recovery_service = RecoveryService(
            self.control_repository,
            self.circuit_breaker_repository,
            protected_action_service=self.recovery_protected_action_service,
            circuit_breaker_service=self.circuit_breaker_service,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_four_level_rollbacks_record_targets_and_validation(self) -> None:
        strategy = self.strategy_service.create(
            track="growth",
            platforms=["youtube"],
            frontstage_roles=["host"],
            content_format="video",
            revenue_path="ads",
            known_risks=["volatility"],
            created_by="operator-1",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=_basis("seed"),
        )
        self.strategy_service.transition(
            strategy.card_no,
            to_status=StrategyCardStatus.SCALE,
            reason="growth",
            basis=_basis("scale"),
            changed_by="operator-1",
        )

        cases = [
            ("skill", "SKL-1", CircuitBreakerRollbackLevel.SKILL, "skill-version:v3"),
            ("strategy", strategy.card_no, CircuitBreakerRollbackLevel.STRATEGY, None),
            ("resource", "RES-1", CircuitBreakerRollbackLevel.RESOURCE, "resource-state:manual-control"),
            ("system", "SYS-1", CircuitBreakerRollbackLevel.SYSTEM, "system-state:pending-rollback"),
        ]

        results = [
            self.rollback_coordinator.execute(
                RollbackExecutionRequest(
                    breaker_ref=f"CBR-00{index + 1}",
                    subject_type=subject_type,
                    subject_id=subject_id,
                    rollback_level=level,
                    requested_by="governor-1",
                    requested_at=_at(index),
                    reason="controlled rollback",
                    target_state_contract=target_contract,
                    recovery_requirements=("review-risk",),
                )
            )
            for index, (subject_type, subject_id, level, target_contract) in enumerate(cases)
        ]

        self.assertEqual([result.record.execution_status for result in results], [RollbackExecutionStatus.COMPLETED] * 4)
        self.assertEqual(results[0].record.target_state_or_version, "skill-version:v3")
        self.assertEqual(results[2].record.target_state_or_version, "resource-state:manual-control")
        self.assertEqual(results[3].record.target_state_or_version, "system-state:pending-rollback")
        updated_strategy = self.strategy_service.get_detail(strategy.card_no)
        self.assertEqual(updated_strategy.status, StrategyCardStatus.RETAIN)
        self.assertEqual(results[1].record.target_state_or_version, "retain")

    def test_partial_failure_creates_active_freeze(self) -> None:
        result = self.rollback_coordinator.execute(
            RollbackExecutionRequest(
                breaker_ref="CBR-0101",
                subject_type="resource",
                subject_id="RES-9",
                rollback_level=CircuitBreakerRollbackLevel.RESOURCE,
                requested_by="governor-1",
                requested_at=_at(4),
                reason="broken target",
            )
        )
        freeze = self.control_repository.get_active_freeze_record(subject_type="resource", subject_id="RES-9")

        self.assertEqual(result.record.execution_status, RollbackExecutionStatus.PARTIAL_FAILURE)
        self.assertIsNotNone(freeze)
        self.assertEqual(freeze.status, RecoveryFreezeStatus.ACTIVE)
        self.assertEqual(freeze.rollback_ref, result.record.rollback_no)

    def test_unlock_requires_explicit_fields_and_valid_target_state(self) -> None:
        rollback = self.control_repository.create_rollback_record(
            self.control_repository.build_rollback_record_draft(
                breaker_ref="CBR-0201",
                subject_type="system",
                subject_id="SYS-1",
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                target_state_or_version="system-state:pending-rollback",
                requested_by="governor-1",
                requested_at=_at(5),
                executed_by="governor-1",
                executed_at=_at(5),
                reason="rollback",
                execution_status="completed",
                validation_status="passed",
                validation_result="validated",
                recovery_requirements=("review-risk",),
                decision_basis={},
                failure_reason=None,
            )
        )
        freeze = self.control_repository.create_freeze_record(
            self.control_repository.build_freeze_record_draft(
                breaker_ref="CBR-0201",
                rollback_ref=rollback.rollback_no,
                subject_type="system",
                subject_id="SYS-1",
                freeze_reason="manual follow-up",
                created_by="system",
                created_at=_at(5),
            )
        )

        missing = self.recovery_service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(6),
                reason="unlock",
                manual_conclusion="",
                responsibility_owner="ops",
                unlock_evidence="ticket-1",
                unlock_target_state=RecoveryUnlockTargetState.MANUAL_CONTROL,
            )
        )
        invalid = self.recovery_service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-1",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(6),
                reason="unlock",
                manual_conclusion="handled",
                responsibility_owner="ops",
                unlock_evidence="ticket-1",
                unlock_target_state="resume-normal",
            )
        )

        self.assertEqual(missing.blocking_reason, "manual-conclusion-required")
        self.assertEqual(invalid.blocking_reason, "invalid-unlock-target-state")
        self.assertEqual(self.control_repository.get_active_freeze_record(subject_type="system", subject_id="SYS-1").status, RecoveryFreezeStatus.ACTIVE)

    def test_high_risk_unlock_is_blocked_by_governance_boundary_before_mutation(self) -> None:
        breaker = self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-2",
                observed_at=_at(7),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )
        rollback = self.control_repository.create_rollback_record(
            self.control_repository.build_rollback_record_draft(
                breaker_ref=breaker.breaker_no,
                subject_type="system",
                subject_id="SYS-2",
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                target_state_or_version="manual-control",
                requested_by="governor-1",
                requested_at=_at(7),
                executed_by="governor-1",
                executed_at=_at(7),
                reason="rollback",
                execution_status="completed",
                validation_status="passed",
                validation_result="validated",
                recovery_requirements=("review-risk",),
                decision_basis={},
                failure_reason=None,
            )
        )
        freeze = self.control_repository.create_freeze_record(
            self.control_repository.build_freeze_record_draft(
                breaker_ref=breaker.breaker_no,
                rollback_ref=rollback.rollback_no,
                subject_type="system",
                subject_id="SYS-2",
                freeze_reason="manual follow-up",
                created_by="system",
                created_at=_at(7),
            )
        )

        blocked = self.recovery_service.request_unlock(
            RecoveryUnlockRequest(
                subject_type="system",
                subject_id="SYS-2",
                freeze_ref=freeze.freeze_no,
                requested_by="governor-1",
                requested_at=_at(8),
                reason="unlock",
                manual_conclusion="operator takeover",
                responsibility_owner="ops-lead",
                unlock_evidence="ticket-2",
                unlock_target_state=RecoveryUnlockTargetState.MANUAL_CONTROL,
                is_high_risk=True,
            ),
            capabilities=(GovernanceCapability.INITIATE,),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "protected-action-governance-approval-required")
        detail = self.protected_action_service.get_action_detail(
            action_type="execute-high-risk-recovery",
            subject_type="system",
            subject_id="SYS-2",
        )
        self.assertEqual(detail.audits[-1].event_type.value, "review-required")
        self.assertEqual(self.control_repository.get_active_freeze_record(subject_type="system", subject_id="SYS-2").status, RecoveryFreezeStatus.ACTIVE)

    def test_recovery_rejects_breaker_ref_not_bound_to_latest_rollback(self) -> None:
        good_breaker = self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-3",
                observed_at=_at(9),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )
        other_breaker = self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-OTHER",
                observed_at=_at(10),
                manual_hours_spent=20.0,
                manual_hours_budget=10.0,
                evidence_complete=True,
            )
        )
        self.control_repository.create_rollback_record(
            self.control_repository.build_rollback_record_draft(
                breaker_ref=good_breaker.breaker_no,
                subject_type="system",
                subject_id="SYS-3",
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                target_state_or_version="pending-recovery",
                requested_by="governor-1",
                requested_at=_at(9),
                executed_by="governor-1",
                executed_at=_at(9),
                reason="rollback",
                execution_status="completed",
                validation_status="passed",
                validation_result="validated",
                recovery_requirements=("review-risk", "confirm-owner"),
                decision_basis={},
                failure_reason=None,
            )
        )

        result = self.recovery_service.evaluate_recovery(
            RecoveryCheckRequest(
                breaker_ref=other_breaker.breaker_no,
                subject_type="system",
                subject_id="SYS-3",
                requested_by="governor-1",
                requested_at=_at(11),
                completed_requirements=("review-risk", "confirm-owner"),
            )
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "recovery-breaker-ref-mismatch")

    def test_recovery_readiness_query_is_read_only_and_blocks_missing_requirements(self) -> None:
        breaker = self.circuit_breaker_service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="SYS-3",
                observed_at=_at(9),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )
        rollback = self.control_repository.create_rollback_record(
            self.control_repository.build_rollback_record_draft(
                breaker_ref=breaker.breaker_no,
                subject_type="system",
                subject_id="SYS-3",
                rollback_level=CircuitBreakerRollbackLevel.SYSTEM,
                target_state_or_version="pending-recovery",
                requested_by="governor-1",
                requested_at=_at(9),
                executed_by="governor-1",
                executed_at=_at(9),
                reason="rollback",
                execution_status="completed",
                validation_status="passed",
                validation_result="validated",
                recovery_requirements=("review-risk", "confirm-owner"),
                decision_basis={},
                failure_reason=None,
            )
        )

        before_count = len(self.control_repository.list_rollback_records(subject_type="system", subject_id="SYS-3"))
        result = self.recovery_service.evaluate_recovery(
            RecoveryCheckRequest(
                breaker_ref=breaker.breaker_no,
                subject_type="system",
                subject_id="SYS-3",
                requested_by="governor-1",
                requested_at=_at(10),
                completed_requirements=("review-risk",),
            )
        )
        after_count = len(self.control_repository.list_rollback_records(subject_type="system", subject_id="SYS-3"))

        self.assertEqual(rollback.rollback_no, result.rollback_ref)
        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "recovery-requirements-missing")
        self.assertEqual(result.missing_requirements, ("review-critical-risk-events",))
        self.assertEqual(before_count, after_count)


def _basis(source_ref: str) -> StrategyCardEvidence:
    return StrategyCardEvidence(
        source_type="review",
        source_ref=source_ref,
        summary="evidence",
        thirty_day_win_rate=0.7,
        thirty_day_profit_contribution=1000.0,
    )


def _at(minute: int) -> datetime:
    return datetime(2026, 4, 17, 0, minute, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()