from __future__ import annotations

from datetime import datetime
from typing import Protocol

from src.domain.critic.models import CriticEvaluation, CriticEvidenceStatus, CriticSubjectType
from src.domain.experiment.models import (
    ExperimentDetail,
    ExperimentRecord,
    ExperimentResultLink,
    ExperimentResultLinkSource,
    ExperimentTransitionEntry,
    SharedAttributionStatus,
)
from src.domain.replay.models import (
    ReplayComparisonRow,
    ReplayDetail,
    ReplayEvent,
    ReplayExportResult,
    ReplaySemanticMarker,
    ReplaySubjectType,
    ReplayTrustState,
)
from src.domain.state_snapshot.models import SnapshotSubjectType, StateSnapshot
from src.domain.strategy.models import StrategyCardRecord, StrategyTransitionEntry


class ExperimentGateway(Protocol):
    def get_detail(self, experiment_no: str) -> ExperimentDetail:
        ...

    def list_by_strategy_card_ref(self, strategy_card_ref: str) -> tuple[ExperimentRecord, ...]:
        ...

    def list_by_window(
        self,
        *,
        window_start: datetime,
        window_end: datetime,
    ) -> tuple[ExperimentRecord, ...]:
        ...


class StrategyGateway(Protocol):
    def get_detail(self, card_no: str) -> StrategyCardRecord:
        ...

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        ...


class SnapshotGateway(Protocol):
    def list_snapshots(
        self,
        *,
        subject_type: SnapshotSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> tuple[StateSnapshot, ...]:
        ...


class CriticGateway(Protocol):
    def list_evaluations(
        self,
        *,
        subject_type: CriticSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> tuple[CriticEvaluation, ...]:
        ...


class ReplayService:
    def __init__(
        self,
        *,
        experiment_gateway: ExperimentGateway,
        strategy_gateway: StrategyGateway,
        snapshot_gateway: SnapshotGateway,
        critic_gateway: CriticGateway,
    ) -> None:
        self.experiment_gateway = experiment_gateway
        self.strategy_gateway = strategy_gateway
        self.snapshot_gateway = snapshot_gateway
        self.critic_gateway = critic_gateway

    def get_experiment_replay(self, experiment_no: str) -> ReplayDetail:
        detail = self.experiment_gateway.get_detail(experiment_no)
        experiment = detail.experiment
        snapshots = self.snapshot_gateway.list_snapshots(
            subject_type=SnapshotSubjectType.EXPERIMENT,
            subject_id=experiment_no,
        )
        evaluations = self.critic_gateway.list_evaluations(
            subject_type=CriticSubjectType.EXPERIMENT,
            subject_id=experiment_no,
        )

        events: list[ReplayEvent] = []
        markers: list[ReplaySemanticMarker] = []
        events.extend(self._experiment_history_events(detail.history))
        link_events, link_markers = self._result_link_events(detail)
        events.extend(link_events)
        markers.extend(link_markers)
        snapshot_events, snapshot_markers = self._snapshot_events(snapshots)
        events.extend(snapshot_events)
        markers.extend(snapshot_markers)
        evaluation_events, evaluation_markers = self._evaluation_events(evaluations)
        events.extend(evaluation_events)
        markers.extend(evaluation_markers)

        return ReplayDetail(
            subject_type=ReplaySubjectType.EXPERIMENT,
            subject_id=experiment.experiment_no,
            window_start=experiment.window_start,
            window_end=experiment.window_end,
            final_state=experiment.status.value,
            trust_state=self._trust_state(markers),
            semantic_markers=self._dedupe_markers(markers),
            events=tuple(sorted(events, key=lambda item: (item.timestamp, item.event_type, item.title))),
        )

    def get_strategy_replay(self, card_no: str) -> ReplayDetail:
        card = self.strategy_gateway.get_detail(card_no)
        experiments = self.experiment_gateway.list_by_strategy_card_ref(card_no)
        strategy_events = [
            ReplayEvent(
                timestamp=entry.changed_at,
                event_type="strategy-transition",
                title=f"Strategy {entry.from_status.value}->{entry.to_status.value}",
                summary=entry.reason,
                refs={"card_no": card.card_no},
            )
            for entry in self.strategy_gateway.list_history(card_no)
        ]
        experiment_replays = [self.get_experiment_replay(experiment.experiment_no) for experiment in experiments]
        markers: list[ReplaySemanticMarker] = []
        events = list(strategy_events)
        for replay in experiment_replays:
            markers.extend(replay.semantic_markers)
            for event in replay.events:
                events.append(
                    ReplayEvent(
                        timestamp=event.timestamp,
                        event_type=event.event_type,
                        title=event.title,
                        summary=event.summary,
                        refs={**event.refs, "strategy_card_ref": card.card_no},
                        semantic_markers=event.semantic_markers,
                    )
                )

        window_start = min((replay.window_start for replay in experiment_replays if replay.window_start is not None), default=card.created_at)
        window_end = max((replay.window_end for replay in experiment_replays if replay.window_end is not None), default=card.last_transition_at)
        return ReplayDetail(
            subject_type=ReplaySubjectType.STRATEGY,
            subject_id=card.card_no,
            window_start=window_start,
            window_end=window_end,
            final_state=card.status.value,
            trust_state=self._trust_state(markers),
            semantic_markers=self._dedupe_markers(markers),
            events=tuple(sorted(events, key=lambda item: (item.timestamp, item.event_type, item.title))),
        )

    def compare_experiments_by_window(
        self,
        *,
        window_start: datetime,
        window_end: datetime,
        strategy_card_ref: str | None = None,
    ) -> tuple[ReplayComparisonRow, ...]:
        if strategy_card_ref is not None:
            experiments = self.experiment_gateway.list_by_strategy_card_ref(strategy_card_ref)
            experiments = tuple(
                experiment
                for experiment in experiments
                if experiment.window_start <= window_end and experiment.window_end >= window_start
            )
        else:
            experiments = self.experiment_gateway.list_by_window(
                window_start=window_start,
                window_end=window_end,
            )

        rows: list[ReplayComparisonRow] = []
        for experiment in experiments:
            snapshots = self.snapshot_gateway.list_snapshots(
                subject_type=SnapshotSubjectType.EXPERIMENT,
                subject_id=experiment.experiment_no,
                window_start=window_start,
                window_end=window_end,
            )
            evaluations = self.critic_gateway.list_evaluations(
                subject_type=CriticSubjectType.EXPERIMENT,
                subject_id=experiment.experiment_no,
                window_start=window_start,
                window_end=window_end,
            )
            latest_snapshot = snapshots[-1] if snapshots else None
            latest_evaluation = evaluations[-1] if evaluations else None
            markers: list[ReplaySemanticMarker] = []
            if latest_snapshot is not None:
                markers.extend(self._snapshot_markers(latest_snapshot))
            if latest_evaluation is not None:
                markers.extend(self._evaluation_markers(latest_evaluation))
            rows.append(
                ReplayComparisonRow(
                    subject_id=experiment.experiment_no,
                    strategy_card_ref=experiment.strategy_card_ref,
                    snapshot_ref=latest_snapshot.snapshot_no if latest_snapshot is not None else None,
                    evaluation_ref=latest_evaluation.evaluation_no if latest_evaluation is not None else None,
                    recommendation=latest_evaluation.recommendation.value if latest_evaluation and latest_evaluation.recommendation else None,
                    evidence_status=latest_evaluation.evidence_status.value if latest_evaluation is not None else None,
                    blocking_reason=(
                        latest_evaluation.blocking_reason
                        if latest_evaluation is not None
                        else (latest_snapshot.incomplete_reason if latest_snapshot is not None else "replay-no-snapshot")
                    ),
                    decision_basis=(latest_evaluation.evidence_summary if latest_evaluation is not None else {}),
                    semantic_markers=self._dedupe_markers(markers),
                )
            )
        return tuple(rows)

    def export_replay(
        self,
        replay: ReplayDetail,
        *,
        semantic_fields_supported: bool,
    ) -> ReplayExportResult:
        if semantic_fields_supported:
            return ReplayExportResult(
                trust_state=replay.trust_state,
                semantic_fields_supported=True,
                degraded_reason=None,
                payload={
                    "subject_type": replay.subject_type.value,
                    "subject_id": replay.subject_id,
                    "window_start": replay.window_start.isoformat() if replay.window_start else None,
                    "window_end": replay.window_end.isoformat() if replay.window_end else None,
                    "final_state": replay.final_state,
                    "trust_state": replay.trust_state.value,
                    "semantic_markers": [self._marker_payload(marker) for marker in replay.semantic_markers],
                    "events": [self._event_payload(event, include_semantics=True) for event in replay.events],
                },
            )
        degraded = len(replay.semantic_markers) > 0
        trust_state = ReplayTrustState.SEMANTIC_DEGRADED if degraded else replay.trust_state
        return ReplayExportResult(
            trust_state=trust_state,
            semantic_fields_supported=False,
            degraded_reason="semantic-fields-not-supported" if degraded else None,
            payload={
                "subject_type": replay.subject_type.value,
                "subject_id": replay.subject_id,
                "window_start": replay.window_start.isoformat() if replay.window_start else None,
                "window_end": replay.window_end.isoformat() if replay.window_end else None,
                "final_state": replay.final_state,
                "trust_state": trust_state.value,
                "degraded_reason": "semantic-fields-not-supported" if degraded else None,
                "events": [self._event_payload(event, include_semantics=False) for event in replay.events],
            },
        )

    def _experiment_history_events(
        self,
        history: tuple[ExperimentTransitionEntry, ...],
    ) -> list[ReplayEvent]:
        return [
            ReplayEvent(
                timestamp=entry.changed_at,
                event_type="experiment-transition",
                title=f"Experiment {entry.from_status.value}->{entry.to_status.value}",
                summary=entry.reason,
                refs={
                    "approval_ref": entry.approval_ref or "",
                    "audit_ref": entry.audit_ref or "",
                },
                semantic_markers=(() if not entry.blocked else (ReplaySemanticMarker("transition-blocked", entry.blocking_reason or "transition blocked"),)),
            )
            for entry in history
        ]

    def _result_link_events(
        self,
        detail: ExperimentDetail,
    ) -> tuple[list[ReplayEvent], list[ReplaySemanticMarker]]:
        if detail.result_summary is None:
            return ([], [])
        events: list[ReplayEvent] = []
        markers: list[ReplaySemanticMarker] = []
        for link in detail.result_summary.links:
            link_markers = self._link_markers(link)
            markers.extend(link_markers)
            events.append(
                ReplayEvent(
                    timestamp=link.linked_at,
                    event_type="result-link",
                    title=f"Result link {link.entry_no}",
                    summary=f"{link.ledger_type} via {link.link_source.value}",
                    refs={"entry_no": link.entry_no, "experiment_no": link.experiment_no},
                    semantic_markers=tuple(link_markers),
                )
            )
        return (events, markers)

    def _snapshot_events(
        self,
        snapshots: tuple[StateSnapshot, ...],
    ) -> tuple[list[ReplayEvent], list[ReplaySemanticMarker]]:
        events: list[ReplayEvent] = []
        markers: list[ReplaySemanticMarker] = []
        for snapshot in snapshots:
            snapshot_markers = self._snapshot_markers(snapshot)
            markers.extend(snapshot_markers)
            events.append(
                ReplayEvent(
                    timestamp=snapshot.generated_at or snapshot.window_end,
                    event_type="state-snapshot",
                    title=f"Snapshot {snapshot.snapshot_no}",
                    summary=f"formal-use={snapshot.include_in_formal_decision}; evidence_complete={snapshot.evidence_complete}",
                    refs={"snapshot_no": snapshot.snapshot_no},
                    semantic_markers=tuple(snapshot_markers),
                )
            )
        return (events, markers)

    def _evaluation_events(
        self,
        evaluations: tuple[CriticEvaluation, ...],
    ) -> tuple[list[ReplayEvent], list[ReplaySemanticMarker]]:
        events: list[ReplayEvent] = []
        markers: list[ReplaySemanticMarker] = []
        for evaluation in evaluations:
            evaluation_markers = self._evaluation_markers(evaluation)
            markers.extend(evaluation_markers)
            recommendation = evaluation.recommendation.value if evaluation.recommendation is not None else "blocked"
            events.append(
                ReplayEvent(
                    timestamp=evaluation.generated_at or evaluation.window_end,
                    event_type="critic-evaluation",
                    title=f"Critic {evaluation.evaluation_no}",
                    summary=f"recommendation={recommendation}; evidence_status={evaluation.evidence_status.value}",
                    refs={
                        "evaluation_no": evaluation.evaluation_no,
                        "snapshot_ref": evaluation.snapshot_ref or "",
                        "weight_version_no": evaluation.weight_version_no,
                    },
                    semantic_markers=tuple(evaluation_markers),
                )
            )
        return (events, markers)

    def _link_markers(self, link: ExperimentResultLink) -> list[ReplaySemanticMarker]:
        markers: list[ReplaySemanticMarker] = []
        if link.link_source == ExperimentResultLinkSource.MANUAL:
            markers.append(ReplaySemanticMarker("manual-source", "result linked manually", {"entry_no": link.entry_no}))
        if link.link_source == ExperimentResultLinkSource.ADAPTER:
            markers.append(ReplaySemanticMarker("adapter-source", "result linked via adapter", {"entry_no": link.entry_no}))
        if link.shared_group_ref is not None or link.shared_attribution_status != SharedAttributionStatus.NONE:
            markers.append(
                ReplaySemanticMarker(
                    "shared-attribution",
                    "result uses shared attribution semantics",
                    {"entry_no": link.entry_no, "share_group_ref": link.shared_group_ref},
                )
            )
        return markers

    def _snapshot_markers(self, snapshot: StateSnapshot) -> list[ReplaySemanticMarker]:
        markers: list[ReplaySemanticMarker] = []
        if not snapshot.evidence_complete:
            markers.append(
                ReplaySemanticMarker(
                    "snapshot-incomplete",
                    snapshot.incomplete_reason or "snapshot evidence incomplete",
                    {"snapshot_no": snapshot.snapshot_no},
                )
            )
        if not snapshot.include_in_formal_decision:
            markers.append(
                ReplaySemanticMarker(
                    "formal-use-blocked",
                    snapshot.incomplete_reason or "snapshot not allowed for formal decision",
                    {"snapshot_no": snapshot.snapshot_no},
                )
            )
        return markers

    def _evaluation_markers(self, evaluation: CriticEvaluation) -> list[ReplaySemanticMarker]:
        markers: list[ReplaySemanticMarker] = []
        if evaluation.evidence_status != CriticEvidenceStatus.SUFFICIENT:
            markers.append(
                ReplaySemanticMarker(
                    evaluation.evidence_status.value,
                    evaluation.blocking_reason or evaluation.evidence_status.value,
                    {"evaluation_no": evaluation.evaluation_no},
                )
            )
        return markers

    def _trust_state(self, markers: list[ReplaySemanticMarker]) -> ReplayTrustState:
        return ReplayTrustState.QUALIFIED if markers else ReplayTrustState.AUDIT_READY

    def _dedupe_markers(
        self,
        markers: list[ReplaySemanticMarker] | tuple[ReplaySemanticMarker, ...],
    ) -> tuple[ReplaySemanticMarker, ...]:
        seen: set[tuple[str, str]] = set()
        unique: list[ReplaySemanticMarker] = []
        for marker in markers:
            key = (marker.code, marker.summary)
            if key in seen:
                continue
            seen.add(key)
            unique.append(marker)
        return tuple(unique)

    def _marker_payload(self, marker: ReplaySemanticMarker) -> dict[str, object]:
        return {
            "code": marker.code,
            "summary": marker.summary,
            "details": dict(marker.details),
        }

    def _event_payload(self, event: ReplayEvent, *, include_semantics: bool) -> dict[str, object]:
        payload = {
            "timestamp": event.timestamp.isoformat(),
            "event_type": event.event_type,
            "title": event.title,
            "summary": event.summary,
            "refs": dict(event.refs),
        }
        if include_semantics:
            payload["semantic_markers"] = [self._marker_payload(marker) for marker in event.semantic_markers]
        return payload
