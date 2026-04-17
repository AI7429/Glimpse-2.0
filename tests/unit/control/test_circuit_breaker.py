from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.control.circuit_breaker import CircuitBreakerService
from src.domain.control.models import (
    CircuitBreakerEvaluationSnapshot,
    CircuitBreakerExecutionRequest,
    CircuitBreakerRecord,
    CircuitBreakerRecordDraft,
    CircuitBreakerResolutionStatus,
    CircuitBreakerRollbackLevel,
    CircuitBreakerScope,
    CircuitBreakerSeverity,
)


class InMemoryCircuitBreakerRepository:
    def __init__(self) -> None:
        self.records: list[CircuitBreakerRecord] = []

    def create_record(self, draft: CircuitBreakerRecordDraft) -> CircuitBreakerRecord:
        for record in self.records:
            if (
                record.subject_type == draft.subject_type
                and record.subject_id == draft.subject_id
                and record.blocked_scope == draft.blocked_scope
                and record.resolution_status == CircuitBreakerResolutionStatus.ACTIVE
            ):
                return record
        record = CircuitBreakerRecord(
            id=f"record-{len(self.records) + 1}",
            breaker_no=f"CBR-{len(self.records) + 1:04d}",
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
            triggered_at=draft.triggered_at,
            resolved_at=draft.resolved_at,
        )
        self.records.append(record)
        return record

    def list_records(
        self,
        *,
        resolution_status: CircuitBreakerResolutionStatus | None = None,
        blocked_scope: CircuitBreakerScope | None = None,
        subject_type: str | None = None,
        subject_id: str | None = None,
    ) -> list[CircuitBreakerRecord]:
        records = list(self.records)
        if resolution_status is not None:
            records = [record for record in records if record.resolution_status == resolution_status]
        if blocked_scope is not None:
            records = [record for record in records if record.blocked_scope == blocked_scope]
        if subject_type is not None:
            records = [record for record in records if record.subject_type == subject_type]
        if subject_id is not None:
            records = [record for record in records if record.subject_id == subject_id]
        return records

    def get_latest_record(self, *, subject_type: str, subject_id: str) -> CircuitBreakerRecord | None:
        matches = [
            record
            for record in self.records
            if record.subject_type == subject_type and record.subject_id == subject_id
        ]
        return matches[-1] if matches else None


def _observed_at() -> datetime:
    return datetime(2026, 4, 16, 12, 0, tzinfo=timezone.utc)


class CircuitBreakerServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = InMemoryCircuitBreakerRepository()
        self.service = CircuitBreakerService(self.repository)

    def test_major_risk_events_trigger_critical_breaker_record(self) -> None:
        record = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(12.0, 12.5, 12.0),
                manual_hours_spent=4.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )

        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.severity, CircuitBreakerSeverity.CRITICAL)
        self.assertEqual(record.blocked_scope, CircuitBreakerScope.STRATEGY)
        self.assertEqual(record.rollback_level, CircuitBreakerRollbackLevel.STRATEGY)
        self.assertEqual(record.hit_rule_codes, ("major-risk-events",))

    def test_multiple_rule_hits_choose_highest_priority_and_keep_all_hits(self) -> None:
        assessment = self.service.assess(
            CircuitBreakerEvaluationSnapshot(
                subject_type="resource",
                subject_id="RES-1",
                observed_at=_observed_at(),
                major_risk_event_count=0,
                consecutive_failed_experiments=3,
                net_profit_series=(10.0, 9.0, 8.0),
                manual_hours_spent=18.0,
                manual_hours_budget=10.0,
                evidence_complete=False,
                missing_sources=("ledger",),
            )
        )

        self.assertEqual(
            tuple(trigger.rule_code for trigger in assessment.hit_rules),
            (
                "insufficient-evidence",
                "repeated-experiment-failures",
                "net-profit-deterioration",
                "manual-hours-over-budget",
            ),
        )
        self.assertIsNotNone(assessment.selected_trigger)
        assert assessment.selected_trigger is not None
        self.assertEqual(assessment.selected_trigger.rule_code, "insufficient-evidence")
        self.assertEqual(assessment.selected_trigger.recovery_requirements, ("collect-missing-evidence",))

    def test_system_breaker_blocks_downstream_action(self) -> None:
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="system",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(12.0, 11.0, 10.0),
                manual_hours_spent=2.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )

        blocked = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="strategy",
                subject_id="STR-9",
                requested_by="governor-1",
                requested_at=_observed_at(),
                is_high_risk=True,
            )
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "circuit-breaker-active")
        self.assertEqual(blocked.blocked_scope, CircuitBreakerScope.SYSTEM)

    def test_exact_scope_breaker_does_not_block_unrelated_subject(self) -> None:
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(12.0, 11.0, 10.0),
                manual_hours_spent=2.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )

        allowed = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="strategy",
                subject_id="STR-2",
                requested_by="governor-1",
                requested_at=_observed_at(),
                is_high_risk=True,
            )
        )

        self.assertTrue(allowed.allowed)
        self.assertIsNone(allowed.breaker_ref)

    def test_low_risk_action_is_not_blocked_by_active_breaker(self) -> None:
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )

        allowed = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="read-only-status",
                subject_type="strategy",
                subject_id="STR-1",
                requested_by="analyst-1",
                requested_at=_observed_at(),
                is_high_risk=False,
            )
        )

        self.assertTrue(allowed.allowed)
        self.assertIsNone(allowed.blocking_reason)


if __name__ == "__main__":
    unittest.main()