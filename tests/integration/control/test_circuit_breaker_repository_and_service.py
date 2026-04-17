from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.control.circuit_breaker import CircuitBreakerService
from src.domain.control.models import (
    CircuitBreakerEvaluationSnapshot,
    CircuitBreakerExecutionRequest,
    CircuitBreakerResolutionStatus,
    CircuitBreakerScope,
)
from src.infrastructure.persistence.control.repository import CircuitBreakerRepository


def _observed_at() -> datetime:
    return datetime(2026, 4, 16, 12, 0, tzinfo=timezone.utc)


class CircuitBreakerRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = CircuitBreakerRepository(self.connection)
        self.repository.initialize_schema()
        self.service = CircuitBreakerService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_trigger_persists_structured_record_and_latest_detail(self) -> None:
        record = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="resource",
                subject_id="EXP-1",
                observed_at=_observed_at(),
                major_risk_event_count=0,
                consecutive_failed_experiments=3,
                net_profit_series=(6.0, 5.5, 5.0),
                manual_hours_spent=4.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )
        latest = self.repository.get_latest_record(subject_type="resource", subject_id="EXP-1")

        self.assertIsNotNone(record)
        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual(latest.breaker_no, record.breaker_no)
        self.assertEqual(latest.recovery_requirements, ("pause-similar-experiments",))
        self.assertEqual(latest.hit_rule_codes, ("repeated-experiment-failures", "net-profit-deterioration"))

    def test_active_breaker_uniqueness_returns_existing_active_record(self) -> None:
        first = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(9.0, 8.5, 8.0),
                manual_hours_spent=4.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )
        second = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=4,
                consecutive_failed_experiments=0,
                net_profit_series=(8.0, 7.5, 7.0),
                manual_hours_spent=4.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )
        active = self.repository.list_records(
            resolution_status=CircuitBreakerResolutionStatus.ACTIVE,
            subject_type="strategy",
            subject_id="STR-1",
        )

        self.assertEqual(first.breaker_no, second.breaker_no)
        self.assertEqual(len(active), 1)

    def test_execution_gate_blocks_system_scope_but_not_unrelated_exact_scope(self) -> None:
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="system",
                subject_id="system",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(10.0, 9.0, 8.0),
                manual_hours_spent=2.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-1",
                observed_at=_observed_at(),
                major_risk_event_count=3,
                consecutive_failed_experiments=0,
                net_profit_series=(10.0, 9.5, 9.0),
                manual_hours_spent=2.0,
                manual_hours_budget=8.0,
                evidence_complete=True,
            )
        )

        blocked = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="resource",
                subject_id="RES-9",
                requested_by="governor-1",
                requested_at=_observed_at(),
                is_high_risk=True,
            )
        )
        unrelated = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="strategy",
                subject_id="STR-9",
                requested_by="governor-1",
                requested_at=_observed_at(),
                is_high_risk=True,
            )
        )
        exact = self.service.evaluate_execution(
            CircuitBreakerExecutionRequest(
                action_type="execute-high-risk-recovery",
                subject_type="strategy",
                subject_id="STR-1",
                requested_by="governor-1",
                requested_at=_observed_at(),
                is_high_risk=True,
            )
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocked_scope, CircuitBreakerScope.SYSTEM)
        self.assertFalse(exact.allowed)
        self.assertEqual(exact.blocked_scope, CircuitBreakerScope.SYSTEM)
        self.assertFalse(unrelated.allowed)

    def test_record_queries_are_read_only(self) -> None:
        self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="resource",
                subject_id="EXP-3",
                observed_at=_observed_at(),
                major_risk_event_count=0,
                consecutive_failed_experiments=0,
                net_profit_series=(),
                manual_hours_spent=None,
                manual_hours_budget=None,
                evidence_complete=False,
                missing_sources=("ledger", "manual-hours"),
            )
        )

        first = self.repository.list_records(resolution_status=CircuitBreakerResolutionStatus.ACTIVE)
        second = self.repository.list_records(resolution_status=CircuitBreakerResolutionStatus.ACTIVE)

        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)

    def test_higher_severity_trigger_upgrades_existing_active_record(self) -> None:
        first = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-2",
                observed_at=_observed_at(),
                manual_hours_spent=16.0,
                manual_hours_budget=10.0,
                evidence_complete=True,
            )
        )
        upgraded = self.service.trigger(
            CircuitBreakerEvaluationSnapshot(
                subject_type="strategy",
                subject_id="STR-2",
                observed_at=datetime(2026, 4, 16, 12, 5, tzinfo=timezone.utc),
                major_risk_event_count=3,
                evidence_complete=True,
            )
        )
        latest = self.repository.get_latest_record(subject_type="strategy", subject_id="STR-2")

        self.assertEqual(first.breaker_no, upgraded.breaker_no)
        self.assertEqual(upgraded.severity.value, "critical")
        self.assertEqual(upgraded.trigger_reason, "major-risk-events-threshold-exceeded")
        assert latest is not None
        self.assertEqual(latest.breaker_no, first.breaker_no)
        self.assertEqual(latest.severity.value, "critical")
        self.assertEqual(latest.decision_basis["selected_rule_code"], "major-risk-events")


if __name__ == "__main__":
    unittest.main()