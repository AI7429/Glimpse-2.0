from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from src.domain.critic.models import (
    CriticDimensionScore,
    CriticEvaluation,
    CriticEvidenceStatus,
    CriticRecommendation,
    CriticSubjectType,
    CriticWeightVersion,
)
from src.domain.experiment.models import ExperimentRecord
from src.domain.state_snapshot import SnapshotSubjectType, StateSnapshot


class CriticEvaluationRepository(Protocol):
    def create_evaluation(self, draft: CriticEvaluation) -> CriticEvaluation:
        ...

    def get_by_evaluation_no(self, evaluation_no: str) -> CriticEvaluation:
        ...

    def list_evaluations(
        self,
        *,
        subject_type: CriticSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> list[CriticEvaluation]:
        ...

    def get_current_weight_version(self) -> CriticWeightVersion:
        ...


class ExperimentRepositoryPort(Protocol):
    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        ...


class StateSnapshotRepositoryPort(Protocol):
    def get_by_snapshot_no(self, snapshot_no: str) -> StateSnapshot:
        ...

    def list_snapshots(
        self,
        *,
        subject_type: SnapshotSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> list[StateSnapshot]:
        ...


class CriticService:
    _DIMENSION_KEYS = (
        "revenue_contribution",
        "asset_compounding",
        "transferability",
        "risk_loss",
        "human_effort",
    )

    def __init__(
        self,
        repository: CriticEvaluationRepository,
        *,
        experiment_repository: ExperimentRepositoryPort,
        state_snapshot_repository: StateSnapshotRepositoryPort,
    ) -> None:
        self.repository = repository
        self.experiment_repository = experiment_repository
        self.state_snapshot_repository = state_snapshot_repository

    def evaluate_experiment(
        self,
        experiment_no: str,
        *,
        generated_by: str,
        snapshot_no: str | None = None,
        generated_at: datetime | None = None,
    ) -> CriticEvaluation:
        experiment = self.experiment_repository.get_by_experiment_no(experiment_no)
        snapshot = self._resolve_snapshot(experiment_no, snapshot_no=snapshot_no)
        weight_version = self.repository.get_current_weight_version()
        when = generated_at or _utc_now()
        actor = _required_text(generated_by, "generated_by")

        if snapshot is None:
            return self.repository.create_evaluation(
                CriticEvaluation(
                    id="",
                    evaluation_no="",
                    subject_type=CriticSubjectType.EXPERIMENT,
                    subject_id=experiment.experiment_no,
                    window_start=experiment.window_start,
                    window_end=experiment.window_end,
                    snapshot_ref=None,
                    weight_version_no=weight_version.version_no,
                    dimension_scores=(),
                    total_score=None,
                    recommendation=None,
                    evidence_status=CriticEvidenceStatus.DATA_INSUFFICIENT,
                    blocking_reason="critic-snapshot-required",
                    allow_formal_recommendation=False,
                    evidence_summary={
                        "experiment_no": experiment.experiment_no,
                        "snapshot_present": False,
                    },
                    generated_at=when,
                    generated_by=actor,
                )
            )

        if snapshot.subject_type != SnapshotSubjectType.EXPERIMENT:
            return self.repository.create_evaluation(
                CriticEvaluation(
                    id="",
                    evaluation_no="",
                    subject_type=CriticSubjectType.EXPERIMENT,
                    subject_id=experiment.experiment_no,
                    window_start=snapshot.window_start,
                    window_end=snapshot.window_end,
                    snapshot_ref=snapshot.snapshot_no,
                    weight_version_no=weight_version.version_no,
                    dimension_scores=(),
                    total_score=None,
                    recommendation=None,
                    evidence_status=CriticEvidenceStatus.UNSUPPORTED_SCOPE,
                    blocking_reason="critic-subject-type-not-supported",
                    allow_formal_recommendation=False,
                    evidence_summary={
                        "snapshot_no": snapshot.snapshot_no,
                        "snapshot_subject_type": snapshot.subject_type.value,
                    },
                    generated_at=when,
                    generated_by=actor,
                )
            )

        dimension_scores = self._dimension_scores(snapshot)
        evidence_status, blocking_reason, allow_formal_recommendation = self._evidence_status(snapshot)
        total_score = None
        recommendation = None
        if allow_formal_recommendation:
            total_score = self._total_score(weight_version, dimension_scores)
            recommendation = self._recommendation_for(total_score)

        return self.repository.create_evaluation(
            CriticEvaluation(
                id="",
                evaluation_no="",
                subject_type=CriticSubjectType.EXPERIMENT,
                subject_id=experiment.experiment_no,
                window_start=snapshot.window_start,
                window_end=snapshot.window_end,
                snapshot_ref=snapshot.snapshot_no,
                weight_version_no=weight_version.version_no,
                dimension_scores=dimension_scores,
                total_score=total_score,
                recommendation=recommendation,
                evidence_status=evidence_status,
                blocking_reason=blocking_reason,
                allow_formal_recommendation=allow_formal_recommendation,
                evidence_summary=self._evidence_summary(snapshot, weight_version, dimension_scores),
                generated_at=when,
                generated_by=actor,
            )
        )

    def get_evaluation(self, evaluation_no: str) -> CriticEvaluation:
        return self.repository.get_by_evaluation_no(evaluation_no)

    def list_evaluations(
        self,
        *,
        subject_type: CriticSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> tuple[CriticEvaluation, ...]:
        return tuple(
            self.repository.list_evaluations(
                subject_type=subject_type,
                subject_id=subject_id,
                window_start=window_start,
                window_end=window_end,
            )
        )

    def _resolve_snapshot(
        self,
        experiment_no: str,
        *,
        snapshot_no: str | None,
    ) -> StateSnapshot | None:
        if snapshot_no is not None:
            return self.state_snapshot_repository.get_by_snapshot_no(snapshot_no)
        snapshots = self.state_snapshot_repository.list_snapshots(
            subject_type=SnapshotSubjectType.EXPERIMENT,
            subject_id=experiment_no,
        )
        if not snapshots:
            return None
        return snapshots[-1]

    def _dimension_scores(self, snapshot: StateSnapshot) -> tuple[CriticDimensionScore, ...]:
        input_summary = snapshot.input_summary
        revenue_score = self._revenue_contribution_score(snapshot)
        asset_score = self._asset_compounding_score(snapshot)
        transferability_score = self._transferability_score(snapshot)
        risk_score = self._risk_loss_score(snapshot)
        human_score = self._human_effort_score(snapshot)
        return (
            CriticDimensionScore(
                dimension_key="revenue_contribution",
                score=revenue_score,
                summary=f"operating_net_impact={float(input_summary.get('operating_net_impact', 0.0)):.2f}",
            ),
            CriticDimensionScore(
                dimension_key="asset_compounding",
                score=asset_score,
                summary=f"track_maturity={snapshot.track_maturity}; pattern_effectiveness={snapshot.pattern_effectiveness}",
            ),
            CriticDimensionScore(
                dimension_key="transferability",
                score=transferability_score,
                summary=f"platform_role_state={snapshot.platform_role_state}; frontstage_priority={snapshot.frontstage_priority}",
            ),
            CriticDimensionScore(
                dimension_key="risk_loss",
                score=risk_score,
                summary=f"risk_health={snapshot.risk_health}; risk_severities={input_summary.get('risk_severities', [])}",
            ),
            CriticDimensionScore(
                dimension_key="human_effort",
                score=human_score,
                summary=f"link_source_counts={input_summary.get('link_source_counts', {})}",
            ),
        )

    def _evidence_status(
        self,
        snapshot: StateSnapshot,
    ) -> tuple[CriticEvidenceStatus, str | None, bool]:
        if not snapshot.include_in_formal_decision or not snapshot.evidence_complete:
            return (
                CriticEvidenceStatus.EVIDENCE_INSUFFICIENT,
                snapshot.incomplete_reason or "critic-snapshot-formal-use-blocked",
                False,
            )

        summary = snapshot.input_summary
        formal_ledger_counts = summary.get("formal_ledger_counts", {})
        link_source_counts = summary.get("link_source_counts", {})
        if int(formal_ledger_counts.get("operating", 0)) <= 0:
            return (
                CriticEvidenceStatus.EVIDENCE_INSUFFICIENT,
                "critic-operating-evidence-required",
                False,
            )
        if int(formal_ledger_counts.get("risk", 0)) <= 0:
            return (
                CriticEvidenceStatus.EVIDENCE_INSUFFICIENT,
                "critic-risk-evidence-required",
                False,
            )
        if not link_source_counts:
            return (
                CriticEvidenceStatus.DATA_INSUFFICIENT,
                "critic-human-effort-evidence-required",
                False,
            )
        return (CriticEvidenceStatus.SUFFICIENT, None, True)

    def _evidence_summary(
        self,
        snapshot: StateSnapshot,
        weight_version: CriticWeightVersion,
        dimension_scores: tuple[CriticDimensionScore, ...],
    ) -> dict[str, object]:
        return {
            "snapshot_no": snapshot.snapshot_no,
            "window_start": snapshot.window_start.isoformat(),
            "window_end": snapshot.window_end.isoformat(),
            "weight_version_no": weight_version.version_no,
            "weight_payload": dict(weight_version.weight_payload),
            "input_summary": dict(snapshot.input_summary),
            "dimension_summaries": {
                score.dimension_key: score.summary for score in dimension_scores
            },
        }

    def _revenue_contribution_score(self, snapshot: StateSnapshot) -> float:
        net_impact = float(snapshot.input_summary.get("operating_net_impact", 0.0))
        if net_impact >= 200.0:
            return 92.0
        if net_impact > 0.0:
            return 75.0
        if net_impact == 0.0:
            return 50.0
        if net_impact > -100.0:
            return 28.0
        return 10.0

    def _asset_compounding_score(self, snapshot: StateSnapshot) -> float:
        maturity = snapshot.track_maturity
        effectiveness = snapshot.pattern_effectiveness
        if maturity == "measurable" and effectiveness == "positive":
            return 88.0
        if maturity == "measurable":
            return 65.0
        if maturity == "emerging" and effectiveness in {"positive", "neutral"}:
            return 58.0
        if maturity == "insufficient-evidence":
            return 25.0
        return 35.0

    def _transferability_score(self, snapshot: StateSnapshot) -> float:
        if snapshot.platform_role_state == "active" and snapshot.frontstage_priority == "promote":
            return 85.0
        if snapshot.platform_role_state == "active":
            return 65.0
        if snapshot.platform_role_state == "observed-only":
            return 40.0
        return 20.0

    def _risk_loss_score(self, snapshot: StateSnapshot) -> float:
        risk_health = snapshot.risk_health
        if risk_health == "healthy":
            return 90.0
        if risk_health == "watch":
            return 68.0
        if risk_health == "warning":
            return 35.0
        return 8.0

    def _human_effort_score(self, snapshot: StateSnapshot) -> float:
        link_source_counts = snapshot.input_summary.get("link_source_counts", {})
        adapter_count = int(link_source_counts.get("adapter", 0))
        manual_count = int(link_source_counts.get("manual", 0))
        if adapter_count > 0 and manual_count == 0:
            return 86.0
        if adapter_count > 0 and manual_count > 0:
            return 62.0
        if manual_count > 0:
            return 28.0
        return 40.0

    def _total_score(
        self,
        weight_version: CriticWeightVersion,
        dimension_scores: tuple[CriticDimensionScore, ...],
    ) -> float:
        weights = weight_version.weight_payload
        weighted_sum = 0.0
        for dimension in dimension_scores:
            weighted_sum += dimension.score * float(weights[dimension.dimension_key])
        return round(weighted_sum, 2)

    def _recommendation_for(self, total_score: float) -> CriticRecommendation:
        if total_score >= 80.0:
            return CriticRecommendation.PROMOTE
        if total_score >= 60.0:
            return CriticRecommendation.RETAIN
        if total_score >= 45.0:
            return CriticRecommendation.WATCH
        if total_score >= 30.0:
            return CriticRecommendation.FREEZE
        return CriticRecommendation.RETIRE


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
