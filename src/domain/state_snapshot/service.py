from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Protocol

from src.domain.experiment.models import ExperimentRecord, ExperimentResultLink
from src.domain.ledger.models import LedgerEntry
from src.domain.state_snapshot.models import (
    SnapshotSubjectType,
    StateSnapshot,
    StateSnapshotFormalUseCheck,
)


class StateSnapshotRepository(Protocol):
    def create_snapshot(self, draft: StateSnapshot) -> StateSnapshot:
        ...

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


class ExperimentRepositoryPort(Protocol):
    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        ...

    def list_result_links(self, experiment_no: str) -> list[ExperimentResultLink]:
        ...


class LedgerRepositoryPort(Protocol):
    def get_by_entry_no(self, entry_no: str) -> LedgerEntry:
        ...


class StateSnapshotService:
    _REQUIRED_LEDGER_TYPES = frozenset({"execution", "operating", "risk"})

    def __init__(
        self,
        repository: StateSnapshotRepository,
        *,
        experiment_repository: ExperimentRepositoryPort,
        ledger_repository: LedgerRepositoryPort,
    ) -> None:
        self.repository = repository
        self.experiment_repository = experiment_repository
        self.ledger_repository = ledger_repository

    def generate_for_experiment(
        self,
        experiment_no: str,
        *,
        generated_by: str,
        generated_at: datetime | None = None,
    ) -> StateSnapshot:
        experiment = self.experiment_repository.get_by_experiment_no(experiment_no)
        when = generated_at or _utc_now()
        actor = _required_text(generated_by, "generated_by")

        links = tuple(self.experiment_repository.list_result_links(experiment_no))
        evidence_pairs = self._window_evidence(experiment, links)
        formal_pairs = tuple(
            pair for pair in evidence_pairs if pair[0].include_in_formal_aggregation
        )

        formal_types = {entry.ledger_type for _, entry in formal_pairs}
        missing_sources = tuple(
            ledger_type
            for ledger_type in sorted(self._REQUIRED_LEDGER_TYPES)
            if ledger_type not in formal_types
        )
        evidence_complete = not missing_sources
        incomplete_reason = None if evidence_complete else "missing-required-ledger-coverage"

        input_summary = self._input_summary(experiment, evidence_pairs, formal_pairs)
        snapshot = StateSnapshot(
            id="",
            snapshot_no="",
            subject_type=SnapshotSubjectType.EXPERIMENT,
            subject_id=experiment.experiment_no,
            window_start=experiment.window_start,
            window_end=experiment.window_end,
            platform_role_state=self._platform_role_state(evidence_pairs),
            track_maturity=self._track_maturity(experiment, evidence_pairs, evidence_complete),
            pattern_effectiveness=self._pattern_effectiveness(evidence_pairs),
            risk_health=self._risk_health(evidence_pairs),
            frontstage_priority=self._frontstage_priority(
                evidence_complete=evidence_complete,
                pattern_effectiveness=self._pattern_effectiveness(evidence_pairs),
                risk_health=self._risk_health(evidence_pairs),
            ),
            input_summary=input_summary,
            evidence_complete=evidence_complete,
            incomplete_reason=incomplete_reason,
            missing_sources=missing_sources,
            include_in_formal_decision=evidence_complete,
            generated_at=when,
            generated_by=actor,
        )
        return self.repository.create_snapshot(snapshot)

    def get_snapshot(self, snapshot_no: str) -> StateSnapshot:
        return self.repository.get_by_snapshot_no(snapshot_no)

    def list_snapshots(
        self,
        *,
        subject_type: SnapshotSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> tuple[StateSnapshot, ...]:
        return tuple(
            self.repository.list_snapshots(
                subject_type=subject_type,
                subject_id=subject_id,
                window_start=window_start,
                window_end=window_end,
            )
        )

    def can_use_for_formal_decision(self, snapshot_no: str) -> StateSnapshotFormalUseCheck:
        snapshot = self.repository.get_by_snapshot_no(snapshot_no)
        if snapshot.include_in_formal_decision and snapshot.evidence_complete:
            return StateSnapshotFormalUseCheck(
                allowed=True,
                blocking_reason=None,
                snapshot=snapshot,
            )
        return StateSnapshotFormalUseCheck(
            allowed=False,
            blocking_reason=snapshot.incomplete_reason or "state-snapshot-incomplete",
            snapshot=snapshot,
        )

    def _window_evidence(
        self,
        experiment: ExperimentRecord,
        links: tuple[ExperimentResultLink, ...],
    ) -> tuple[tuple[ExperimentResultLink, LedgerEntry], ...]:
        evidence: list[tuple[ExperimentResultLink, LedgerEntry]] = []
        for link in links:
            if link.ledger_type not in self._REQUIRED_LEDGER_TYPES and link.ledger_type != "market":
                continue
            entry = self.ledger_repository.get_by_entry_no(link.entry_no)
            if experiment.window_start <= entry.occurred_at <= experiment.window_end:
                evidence.append((link, entry))
        return tuple(evidence)

    def _input_summary(
        self,
        experiment: ExperimentRecord,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
        formal_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
    ) -> dict[str, Any]:
        link_source_counts = Counter(link.link_source.value for link, _ in evidence_pairs)
        ledger_counts = Counter(entry.ledger_type for _, entry in evidence_pairs)
        formal_counts = Counter(entry.ledger_type for _, entry in formal_pairs)
        shared_count = sum(1 for link, _ in evidence_pairs if link.shared_group_ref is not None)
        return {
            "experiment_no": experiment.experiment_no,
            "execution_result": experiment.execution_result,
            "critic_conclusion": experiment.critic_conclusion,
            "data_insufficient": experiment.data_insufficient,
            "linked_entry_nos": [entry.entry_no for _, entry in evidence_pairs],
            "ledger_counts": dict(ledger_counts),
            "formal_ledger_counts": dict(formal_counts),
            "link_source_counts": dict(link_source_counts),
            "shared_entry_count": shared_count,
            "risk_severities": [
                str(entry.payload.get("severity", "")).strip().lower()
                for _, entry in evidence_pairs
                if entry.ledger_type == "risk"
            ],
            "operating_net_impact": self._operating_net_impact(evidence_pairs),
        }

    def _platform_role_state(
        self,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
    ) -> str:
        if any(entry.ledger_type == "execution" for _, entry in evidence_pairs):
            return "active"
        if evidence_pairs:
            return "observed-only"
        return "unknown"

    def _track_maturity(
        self,
        experiment: ExperimentRecord,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
        evidence_complete: bool,
    ) -> str:
        if experiment.data_insufficient or not evidence_complete:
            return "insufficient-evidence"
        if any(entry.ledger_type == "operating" for _, entry in evidence_pairs):
            return "measurable"
        if any(entry.ledger_type == "execution" for _, entry in evidence_pairs):
            return "emerging"
        return "unknown"

    def _pattern_effectiveness(
        self,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
    ) -> str:
        impact = self._operating_net_impact(evidence_pairs)
        if impact > 0:
            return "positive"
        if impact < 0:
            return "negative"
        if any(entry.ledger_type == "operating" for _, entry in evidence_pairs):
            return "neutral"
        return "unproven"

    def _risk_health(
        self,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
    ) -> str:
        severities = {
            str(entry.payload.get("severity", "")).strip().lower()
            for _, entry in evidence_pairs
            if entry.ledger_type == "risk"
        }
        if not severities:
            return "healthy"
        if severities.intersection({"critical", "high"}):
            return "critical"
        if severities.intersection({"medium"}):
            return "warning"
        return "watch"

    def _frontstage_priority(
        self,
        *,
        evidence_complete: bool,
        pattern_effectiveness: str,
        risk_health: str,
    ) -> str:
        if not evidence_complete:
            return "hold"
        if pattern_effectiveness == "positive" and risk_health == "healthy":
            return "promote"
        if pattern_effectiveness == "negative" or risk_health == "critical":
            return "deprioritize"
        return "watch"

    def _operating_net_impact(
        self,
        evidence_pairs: tuple[tuple[ExperimentResultLink, LedgerEntry], ...],
    ) -> float:
        total = 0.0
        for _, entry in evidence_pairs:
            if entry.ledger_type != "operating":
                continue
            payload = entry.payload
            if _is_number(payload.get("revenue")):
                total += float(payload["revenue"])
            if _is_number(payload.get("cash_cost")):
                total -= float(payload["cash_cost"])
            if _is_number(payload.get("labor_cost")):
                total -= float(payload["labor_cost"])
            if _is_number(payload.get("experiment_loss")):
                total -= float(payload["experiment_loss"])

            resource = str(payload.get("resource", "")).strip().lower()
            amount = payload.get("amount")
            if not _is_number(amount):
                continue
            numeric_amount = float(amount)
            if resource == "revenue":
                total += numeric_amount
            elif resource in {"cash_cost", "cost", "labor_cost", "experiment_loss"}:
                total -= numeric_amount
        return total


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)
