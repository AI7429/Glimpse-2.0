from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.approval.models import RiskLevel
from src.domain.critic.models import (
    CriticDimensionScore,
    CriticEvaluation,
    CriticEvidenceStatus,
    CriticRecommendation,
    CriticSubjectType,
)
from src.domain.experiment.models import (
    ExperimentDetail,
    ExperimentRecord,
    ExperimentResultLink,
    ExperimentResultSummary,
    ExperimentResultLinkSource,
    ExperimentStatus,
    ExperimentTransitionEntry,
    SharedAttributionStatus,
)
from src.domain.replay import ReplayService, ReplayTrustState
from src.domain.state_snapshot.models import SnapshotSubjectType, StateSnapshot
from src.domain.strategy.models import StrategyCardRecord, StrategyCardStatus, StrategyTransitionEntry


class FakeExperimentGateway:
    def __init__(self, detail: ExperimentDetail) -> None:
        self.detail = detail

    def get_detail(self, experiment_no: str) -> ExperimentDetail:
        return self.detail

    def list_by_strategy_card_ref(self, strategy_card_ref: str):
        return (self.detail.experiment,)

    def list_by_window(self, *, window_start, window_end):
        return (self.detail.experiment,)


class FakeStrategyGateway:
    def __init__(self, card: StrategyCardRecord, history: list[StrategyTransitionEntry]) -> None:
        self.card = card
        self.history = history

    def get_detail(self, card_no: str) -> StrategyCardRecord:
        return self.card

    def list_history(self, card_no: str):
        return list(self.history)


class FakeSnapshotGateway:
    def __init__(self, snapshots: tuple[StateSnapshot, ...]) -> None:
        self.snapshots = snapshots

    def list_snapshots(self, **kwargs):
        return self.snapshots


class FakeCriticGateway:
    def __init__(self, evaluations: tuple[CriticEvaluation, ...]) -> None:
        self.evaluations = evaluations

    def list_evaluations(self, **kwargs):
        return self.evaluations


class ReplayServiceUnitTests(unittest.TestCase):
    def test_experiment_replay_surfaces_semantic_markers(self) -> None:
        detail = _experiment_detail()
        service = ReplayService(
            experiment_gateway=FakeExperimentGateway(detail),
            strategy_gateway=FakeStrategyGateway(_strategy_card(), [_strategy_history()]),
            snapshot_gateway=FakeSnapshotGateway((_snapshot(),)),
            critic_gateway=FakeCriticGateway((_evaluation(),)),
        )

        replay = service.get_experiment_replay("EXP-0001")

        codes = {marker.code for marker in replay.semantic_markers}
        self.assertEqual(replay.trust_state, ReplayTrustState.QUALIFIED)
        self.assertIn("manual-source", codes)
        self.assertIn("shared-attribution", codes)
        self.assertIn("formal-use-blocked", codes)
        self.assertIn("evidence-insufficient", codes)

    def test_export_without_semantic_support_is_degraded(self) -> None:
        detail = _experiment_detail()
        service = ReplayService(
            experiment_gateway=FakeExperimentGateway(detail),
            strategy_gateway=FakeStrategyGateway(_strategy_card(), [_strategy_history()]),
            snapshot_gateway=FakeSnapshotGateway((_snapshot(),)),
            critic_gateway=FakeCriticGateway((_evaluation(),)),
        )

        replay = service.get_experiment_replay("EXP-0001")
        exported = service.export_replay(replay, semantic_fields_supported=False)

        self.assertEqual(exported.trust_state, ReplayTrustState.SEMANTIC_DEGRADED)
        self.assertEqual(exported.degraded_reason, "semantic-fields-not-supported")
        self.assertNotIn("semantic_markers", exported.payload["events"][0])


def _experiment_detail() -> ExperimentDetail:
    link = ExperimentResultLink(
        experiment_no="EXP-0001",
        entry_no="LED-000001",
        ledger_type="operating",
        entry_source_type="manual",
        entry_source_id="SRC-1",
        link_source=ExperimentResultLinkSource.MANUAL,
        linked_by="operator-1",
        linked_at=_at(2),
        shared_group_ref="SHR-1",
        shared_attribution_status=SharedAttributionStatus.APPROVED,
    )
    return ExperimentDetail(
        experiment=_experiment(),
        history=(
            ExperimentTransitionEntry(
                from_status=ExperimentStatus.DRAFT,
                to_status=ExperimentStatus.RUNNING,
                reason="start",
                changed_by="operator-1",
                changed_at=_at(1),
                blocked=False,
            ),
        ),
        result_summary=ExperimentResultSummary(
            experiment_no="EXP-0001",
            links=(link,),
            completion_mode="manual",
        ),
    )


def _experiment() -> ExperimentRecord:
    return ExperimentRecord(
        id="experiment-id-1",
        experiment_no="EXP-0001",
        hypothesis="replay unit test",
        ceu_ref="CEU-1",
        strategy_card_ref="STR-0001",
        window_start=_at(1),
        window_end=_at(3),
        budget_limit=100.0,
        success_criteria=("grow",),
        failure_criteria=("drop",),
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


def _snapshot() -> StateSnapshot:
    return StateSnapshot(
        id="snapshot-id-1",
        snapshot_no="SSN-0001",
        subject_type=SnapshotSubjectType.EXPERIMENT,
        subject_id="EXP-0001",
        window_start=_at(1),
        window_end=_at(3),
        platform_role_state="active",
        track_maturity="emerging",
        pattern_effectiveness="neutral",
        risk_health="watch",
        frontstage_priority="watch",
        input_summary={"formal_ledger_counts": {"execution": 1, "operating": 1}},
        evidence_complete=False,
        incomplete_reason="missing-required-ledger-coverage",
        missing_sources=("risk",),
        include_in_formal_decision=False,
        generated_at=_at(3),
        generated_by="operator-1",
    )


def _evaluation() -> CriticEvaluation:
    return CriticEvaluation(
        id="evaluation-id-1",
        evaluation_no="EVA-0001",
        subject_type=CriticSubjectType.EXPERIMENT,
        subject_id="EXP-0001",
        window_start=_at(1),
        window_end=_at(3),
        snapshot_ref="SSN-0001",
        weight_version_no="WGT-0001",
        dimension_scores=(CriticDimensionScore("revenue_contribution", 50.0, "neutral"),),
        total_score=None,
        recommendation=None,
        evidence_status=CriticEvidenceStatus.EVIDENCE_INSUFFICIENT,
        blocking_reason="critic-risk-evidence-required",
        allow_formal_recommendation=False,
        evidence_summary={"snapshot_no": "SSN-0001"},
        generated_at=_at(3),
        generated_by="operator-1",
    )


def _strategy_card() -> StrategyCardRecord:
    return StrategyCardRecord(
        id="strategy-id-1",
        card_no="STR-0001",
        track="growth",
        platforms=("youtube",),
        frontstage_roles=("host",),
        content_format="short-video",
        revenue_path="ads",
        known_risks=("copyright",),
        latest_result_evidence=None,
        status=StrategyCardStatus.OBSERVE,
        created_by="operator-1",
        created_at=_at(1),
        updated_at=_at(1),
        last_transition_at=_at(1),
        last_transition_reason="created",
        last_transition_basis=None,
        last_transition_by="operator-1",
    )


def _strategy_history() -> StrategyTransitionEntry:
    return StrategyTransitionEntry(
        from_status=StrategyCardStatus.OBSERVE,
        to_status=StrategyCardStatus.RETAIN,
        reason="stable evidence",
        basis=None,
        changed_by="operator-1",
        changed_at=_at(2),
        blocked=False,
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()