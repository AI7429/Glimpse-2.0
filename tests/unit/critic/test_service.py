from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.approval.models import RiskLevel
from src.domain.critic import CriticEvidenceStatus, CriticRecommendation, CriticService, CriticSubjectType
from src.domain.critic.models import CriticEvaluation, CriticWeightVersion
from src.domain.experiment.models import ExperimentRecord, ExperimentStatus
from src.domain.state_snapshot import SnapshotSubjectType, StateSnapshot


class InMemoryCriticRepository:
    def __init__(self) -> None:
        self.evaluations: list[CriticEvaluation] = []
        self.weight_version = CriticWeightVersion(
            id="weight-id-1",
            version_no="WGT-0001",
            effective_month="2026-04",
            weight_payload={
                "revenue_contribution": 0.2,
                "asset_compounding": 0.2,
                "transferability": 0.2,
                "risk_loss": 0.2,
                "human_effort": 0.2,
            },
            change_reason="default",
            expected_impact="stable baseline",
            review_due_at=_at(30),
        )

    def create_evaluation(self, draft: CriticEvaluation) -> CriticEvaluation:
        evaluation = replace(
            draft,
            id=f"evaluation-id-{len(self.evaluations) + 1}",
            evaluation_no=f"EVA-{len(self.evaluations) + 1:04d}",
        )
        self.evaluations.append(evaluation)
        return evaluation

    def get_by_evaluation_no(self, evaluation_no: str) -> CriticEvaluation:
        for evaluation in self.evaluations:
            if evaluation.evaluation_no == evaluation_no:
                return evaluation
        raise LookupError(evaluation_no)

    def list_evaluations(self, *, subject_type, subject_id: str, window_start=None, window_end=None):
        subject_type_value = subject_type.value if isinstance(subject_type, CriticSubjectType) else subject_type
        results = [
            evaluation
            for evaluation in self.evaluations
            if evaluation.subject_type.value == subject_type_value and evaluation.subject_id == subject_id
        ]
        if window_start is not None:
            results = [evaluation for evaluation in results if evaluation.window_start >= window_start]
        if window_end is not None:
            results = [evaluation for evaluation in results if evaluation.window_end <= window_end]
        return results

    def get_current_weight_version(self) -> CriticWeightVersion:
        return self.weight_version


class FakeExperimentRepository:
    def __init__(self, experiment: ExperimentRecord) -> None:
        self.experiment = experiment

    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        if experiment_no != self.experiment.experiment_no:
            raise LookupError(experiment_no)
        return self.experiment


class FakeStateSnapshotRepository:
    def __init__(self, snapshots: list[StateSnapshot]) -> None:
        self.snapshots = snapshots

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


class CriticServiceUnitTests(unittest.TestCase):
    def test_complete_snapshot_generates_formal_recommendation(self) -> None:
        repository = InMemoryCriticRepository()
        snapshot = _snapshot(
            input_summary={
                "formal_ledger_counts": {"execution": 1, "operating": 1, "risk": 1},
                "link_source_counts": {"adapter": 1},
                "operating_net_impact": 280.0,
                "risk_severities": [],
            },
            track_maturity="measurable",
            pattern_effectiveness="positive",
            risk_health="healthy",
            frontstage_priority="promote",
        )
        service = CriticService(
            repository,
            experiment_repository=FakeExperimentRepository(_experiment()),
            state_snapshot_repository=FakeStateSnapshotRepository([snapshot]),
        )

        evaluation = service.evaluate_experiment("EXP-0001", generated_by="operator-1")

        self.assertEqual(evaluation.evidence_status, CriticEvidenceStatus.SUFFICIENT)
        self.assertTrue(evaluation.allow_formal_recommendation)
        self.assertEqual(evaluation.recommendation, CriticRecommendation.PROMOTE)
        self.assertIsNotNone(evaluation.total_score)
        self.assertEqual(len(evaluation.dimension_scores), 5)

    def test_incomplete_snapshot_blocks_formal_recommendation(self) -> None:
        repository = InMemoryCriticRepository()
        snapshot = _snapshot(
            evidence_complete=False,
            include_in_formal_decision=False,
            incomplete_reason="missing-required-ledger-coverage",
            input_summary={
                "formal_ledger_counts": {"execution": 1, "operating": 1},
                "link_source_counts": {"manual": 1},
                "operating_net_impact": 30.0,
                "risk_severities": [],
            },
        )
        service = CriticService(
            repository,
            experiment_repository=FakeExperimentRepository(_experiment()),
            state_snapshot_repository=FakeStateSnapshotRepository([snapshot]),
        )

        evaluation = service.evaluate_experiment("EXP-0001", generated_by="operator-1")

        self.assertEqual(evaluation.evidence_status, CriticEvidenceStatus.EVIDENCE_INSUFFICIENT)
        self.assertFalse(evaluation.allow_formal_recommendation)
        self.assertIsNone(evaluation.recommendation)
        self.assertIsNone(evaluation.total_score)

    def test_single_traffic_signal_is_not_enough_for_promote_recommendation(self) -> None:
        repository = InMemoryCriticRepository()
        snapshot = _snapshot(
            input_summary={
                "formal_ledger_counts": {"execution": 1},
                "link_source_counts": {"manual": 1},
                "operating_net_impact": 0.0,
                "risk_severities": [],
            },
        )
        service = CriticService(
            repository,
            experiment_repository=FakeExperimentRepository(_experiment()),
            state_snapshot_repository=FakeStateSnapshotRepository([snapshot]),
        )

        evaluation = service.evaluate_experiment("EXP-0001", generated_by="operator-1")

        self.assertEqual(evaluation.evidence_status, CriticEvidenceStatus.EVIDENCE_INSUFFICIENT)
        self.assertEqual(evaluation.blocking_reason, "critic-operating-evidence-required")
        self.assertFalse(evaluation.allow_formal_recommendation)

    def test_same_window_generates_new_evaluation_versions(self) -> None:
        repository = InMemoryCriticRepository()
        snapshot = _snapshot(
            input_summary={
                "formal_ledger_counts": {"execution": 1, "operating": 1, "risk": 1},
                "link_source_counts": {"adapter": 1},
                "operating_net_impact": 100.0,
                "risk_severities": ["low"],
            },
        )
        service = CriticService(
            repository,
            experiment_repository=FakeExperimentRepository(_experiment()),
            state_snapshot_repository=FakeStateSnapshotRepository([snapshot]),
        )

        first = service.evaluate_experiment("EXP-0001", generated_by="operator-1", generated_at=_at(20))
        second = service.evaluate_experiment("EXP-0001", generated_by="operator-1", generated_at=_at(21))
        history = service.list_evaluations(subject_type=CriticSubjectType.EXPERIMENT, subject_id="EXP-0001")

        self.assertNotEqual(first.evaluation_no, second.evaluation_no)
        self.assertEqual([evaluation.evaluation_no for evaluation in history], ["EVA-0001", "EVA-0002"])


def _experiment() -> ExperimentRecord:
    return ExperimentRecord(
        id="experiment-id-1",
        experiment_no="EXP-0001",
        hypothesis="critic test",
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


def _snapshot(
    *,
    input_summary: dict[str, object] | None = None,
    evidence_complete: bool = True,
    include_in_formal_decision: bool = True,
    incomplete_reason: str | None = None,
    track_maturity: str = "measurable",
    pattern_effectiveness: str = "positive",
    risk_health: str = "healthy",
    frontstage_priority: str = "watch",
) -> StateSnapshot:
    return StateSnapshot(
        id="snapshot-id-1",
        snapshot_no="SSN-0001",
        subject_type=SnapshotSubjectType.EXPERIMENT,
        subject_id="EXP-0001",
        window_start=_at(1),
        window_end=_at(2),
        platform_role_state="active",
        track_maturity=track_maturity,
        pattern_effectiveness=pattern_effectiveness,
        risk_health=risk_health,
        frontstage_priority=frontstage_priority,
        input_summary=input_summary or {},
        evidence_complete=evidence_complete,
        incomplete_reason=incomplete_reason,
        missing_sources=(),
        include_in_formal_decision=include_in_formal_decision,
        generated_at=_at(3),
        generated_by="operator-1",
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
