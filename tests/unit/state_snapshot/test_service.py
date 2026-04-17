from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.approval.models import RiskLevel
from src.domain.experiment.models import ExperimentRecord, ExperimentResultLink, ExperimentResultLinkSource, ExperimentStatus
from src.domain.ledger.models import LedgerEntry
from src.domain.state_snapshot import SnapshotSubjectType, StateSnapshotService
from src.domain.state_snapshot.models import StateSnapshot


class InMemoryStateSnapshotRepository:
    def __init__(self) -> None:
        self.snapshots: list[StateSnapshot] = []

    def create_snapshot(self, draft: StateSnapshot) -> StateSnapshot:
        snapshot = replace(
            draft,
            id=f"snapshot-id-{len(self.snapshots) + 1}",
            snapshot_no=f"SSN-{len(self.snapshots) + 1:04d}",
        )
        self.snapshots.append(snapshot)
        return snapshot

    def get_by_snapshot_no(self, snapshot_no: str) -> StateSnapshot:
        for snapshot in self.snapshots:
            if snapshot.snapshot_no == snapshot_no:
                return snapshot
        raise LookupError(snapshot_no)

    def list_snapshots(self, *, subject_type, subject_id: str, window_start=None, window_end=None):
        subject_type_value = subject_type.value if isinstance(subject_type, SnapshotSubjectType) else subject_type
        results = [
            snapshot
            for snapshot in self.snapshots
            if snapshot.subject_type.value == subject_type_value and snapshot.subject_id == subject_id
        ]
        if window_start is not None:
            results = [snapshot for snapshot in results if snapshot.window_start >= window_start]
        if window_end is not None:
            results = [snapshot for snapshot in results if snapshot.window_end <= window_end]
        return results


class FakeExperimentRepository:
    def __init__(self, experiment: ExperimentRecord, links: list[ExperimentResultLink]) -> None:
        self.experiment = experiment
        self.links = links

    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        if experiment_no != self.experiment.experiment_no:
            raise LookupError(experiment_no)
        return self.experiment

    def list_result_links(self, experiment_no: str) -> list[ExperimentResultLink]:
        if experiment_no != self.experiment.experiment_no:
            return []
        return list(self.links)


class FakeLedgerRepository:
    def __init__(self, entries: dict[str, LedgerEntry]) -> None:
        self.entries = entries

    def get_by_entry_no(self, entry_no: str) -> LedgerEntry:
        return self.entries[entry_no]


class StateSnapshotServiceUnitTests(unittest.TestCase):
    def test_complete_snapshot_is_generated_with_formal_decision_enabled(self) -> None:
        repository = InMemoryStateSnapshotRepository()
        experiment = _experiment()
        links = [
            _link(experiment.experiment_no, "LED-000001", "execution"),
            _link(experiment.experiment_no, "LED-000002", "operating"),
            _link(experiment.experiment_no, "LED-000003", "risk"),
        ]
        entries = {
            "LED-000001": _ledger_entry("LED-000001", "execution", {"action": "launch", "target": "thumbnail", "result": "improved"}),
            "LED-000002": _ledger_entry("LED-000002", "operating", {"event": "profit", "amount": 120.0, "resource": "revenue"}),
            "LED-000003": _ledger_entry("LED-000003", "risk", {"risk_event": "complaint", "severity": "low"}),
        }
        service = StateSnapshotService(
            repository,
            experiment_repository=FakeExperimentRepository(experiment, links),
            ledger_repository=FakeLedgerRepository(entries),
        )

        snapshot = service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")
        formal_use = service.can_use_for_formal_decision(snapshot.snapshot_no)

        self.assertEqual(snapshot.snapshot_no, "SSN-0001")
        self.assertTrue(snapshot.evidence_complete)
        self.assertTrue(snapshot.include_in_formal_decision)
        self.assertEqual(snapshot.platform_role_state, "active")
        self.assertEqual(snapshot.track_maturity, "measurable")
        self.assertEqual(snapshot.pattern_effectiveness, "positive")
        self.assertEqual(snapshot.risk_health, "watch")
        self.assertEqual(snapshot.frontstage_priority, "watch")
        self.assertTrue(formal_use.allowed)

    def test_missing_required_coverage_keeps_snapshot_queryable_but_blocks_formal_use(self) -> None:
        repository = InMemoryStateSnapshotRepository()
        experiment = _experiment()
        links = [
            _link(experiment.experiment_no, "LED-000001", "execution"),
            _link(experiment.experiment_no, "LED-000002", "operating"),
        ]
        entries = {
            "LED-000001": _ledger_entry("LED-000001", "execution", {"action": "launch", "target": "thumbnail", "result": "improved"}),
            "LED-000002": _ledger_entry("LED-000002", "operating", {"event": "cost", "amount": 20.0, "resource": "cash_cost"}),
        }
        service = StateSnapshotService(
            repository,
            experiment_repository=FakeExperimentRepository(experiment, links),
            ledger_repository=FakeLedgerRepository(entries),
        )

        snapshot = service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")
        formal_use = service.can_use_for_formal_decision(snapshot.snapshot_no)

        self.assertFalse(snapshot.evidence_complete)
        self.assertEqual(snapshot.incomplete_reason, "missing-required-ledger-coverage")
        self.assertEqual(snapshot.missing_sources, ("risk",))
        self.assertFalse(snapshot.include_in_formal_decision)
        self.assertFalse(formal_use.allowed)
        self.assertEqual(formal_use.blocking_reason, "missing-required-ledger-coverage")

    def test_non_formal_result_link_does_not_satisfy_required_coverage(self) -> None:
        repository = InMemoryStateSnapshotRepository()
        experiment = _experiment()
        links = [
            _link(experiment.experiment_no, "LED-000001", "execution"),
            _link(experiment.experiment_no, "LED-000002", "operating"),
            _link(experiment.experiment_no, "LED-000003", "risk", include_in_formal_aggregation=False),
        ]
        entries = {
            "LED-000001": _ledger_entry("LED-000001", "execution", {"action": "launch", "target": "thumbnail", "result": "improved"}),
            "LED-000002": _ledger_entry("LED-000002", "operating", {"event": "profit", "amount": 120.0, "resource": "revenue"}),
            "LED-000003": _ledger_entry("LED-000003", "risk", {"risk_event": "complaint", "severity": "low"}),
        }
        service = StateSnapshotService(
            repository,
            experiment_repository=FakeExperimentRepository(experiment, links),
            ledger_repository=FakeLedgerRepository(entries),
        )

        snapshot = service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")

        self.assertFalse(snapshot.evidence_complete)
        self.assertEqual(snapshot.missing_sources, ("risk",))

    def test_same_window_generation_appends_new_snapshot_versions(self) -> None:
        repository = InMemoryStateSnapshotRepository()
        experiment = _experiment()
        links = [
            _link(experiment.experiment_no, "LED-000001", "execution"),
            _link(experiment.experiment_no, "LED-000002", "operating"),
            _link(experiment.experiment_no, "LED-000003", "risk"),
        ]
        entries = {
            "LED-000001": _ledger_entry("LED-000001", "execution", {"action": "launch", "target": "thumbnail", "result": "improved"}),
            "LED-000002": _ledger_entry("LED-000002", "operating", {"event": "profit", "amount": 120.0, "resource": "revenue"}),
            "LED-000003": _ledger_entry("LED-000003", "risk", {"risk_event": "complaint", "severity": "low"}),
        }
        service = StateSnapshotService(
            repository,
            experiment_repository=FakeExperimentRepository(experiment, links),
            ledger_repository=FakeLedgerRepository(entries),
        )

        first = service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1", generated_at=_at(3))
        second = service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1", generated_at=_at(4))
        history = service.list_snapshots(subject_type=SnapshotSubjectType.EXPERIMENT, subject_id=experiment.experiment_no)

        self.assertNotEqual(first.snapshot_no, second.snapshot_no)
        self.assertEqual([snapshot.snapshot_no for snapshot in history], ["SSN-0001", "SSN-0002"])


def _experiment() -> ExperimentRecord:
    return ExperimentRecord(
        id="exp-id-1",
        experiment_no="EXP-0001",
        hypothesis="test thumbnail",
        ceu_ref="CEU-1",
        strategy_card_ref="STR-1",
        window_start=_at(1),
        window_end=_at(2),
        budget_limit=100.0,
        success_criteria=("ctr improves",),
        failure_criteria=("ctr drops",),
        risk_level=RiskLevel.LOW,
        approval_required=False,
        execution_result=None,
        critic_conclusion=None,
        data_insufficient=False,
        status=ExperimentStatus.RUNNING,
        created_by="operator-1",
        created_at=_at(1),
        updated_at=_at(1),
        last_transition_at=_at(1),
        last_transition_reason="start",
        last_transition_by="operator-1",
    )


def _link(
    experiment_no: str,
    entry_no: str,
    ledger_type: str,
    *,
    include_in_formal_aggregation: bool = True,
) -> ExperimentResultLink:
    return ExperimentResultLink(
        experiment_no=experiment_no,
        entry_no=entry_no,
        ledger_type=ledger_type,
        entry_source_type="manual",
        entry_source_id=f"SRC-{entry_no}",
        link_source=ExperimentResultLinkSource.MANUAL,
        linked_by="operator-1",
        linked_at=_at(1),
        include_in_formal_aggregation=include_in_formal_aggregation,
    )


def _ledger_entry(entry_no: str, ledger_type: str, payload: dict[str, object]) -> LedgerEntry:
    return LedgerEntry(
        id=f"id-{entry_no}",
        entry_no=entry_no,
        ledger_type=ledger_type,
        occurred_at=_at(1),
        source_type="manual",
        source_id=f"SRC-{entry_no}",
        created_by="operator-1",
        payload=payload,
        source_metadata={},
        duplicate_status="normal",
        include_in_aggregation=True,
        duplicate_group_id=None,
        duplicate_note=None,
        duplicate_signature=None,
        idempotency_key=None,
        created_at=_at(1),
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
