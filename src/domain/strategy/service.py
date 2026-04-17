from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import replace
from typing import Any, Protocol

from src.domain.strategy.models import (
    StrategyCardDraft,
    StrategyCardEvidence,
    StrategyCardRecord,
    StrategyCardStatus,
    StrategyTransitionEntry,
    StrategyTransitionResult,
)


class StrategyCardRepository(Protocol):
    def create(self, draft: StrategyCardDraft) -> StrategyCardRecord:
        ...

    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        ...

    def update(self, card_no: str, **changes: Any) -> StrategyCardRecord:
        ...

    def append_history(self, card_no: str, entry: StrategyTransitionEntry) -> StrategyTransitionEntry:
        ...

    def transition_with_history(
        self,
        card_no: str,
        *,
        entry: StrategyTransitionEntry,
        status: StrategyCardStatus,
        latest_result_evidence: StrategyCardEvidence | None,
        updated_at: datetime,
        last_transition_at: datetime,
        last_transition_reason: str,
        last_transition_basis: StrategyCardEvidence | None,
        last_transition_by: str,
    ) -> tuple[StrategyCardRecord, StrategyTransitionEntry]:
        ...

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        ...

    def list_by_statuses(self, statuses: tuple[StrategyCardStatus, ...]) -> list[StrategyCardRecord]:
        ...

    def list_all(self) -> list[StrategyCardRecord]:
        ...


class StrategyCardService:
    def __init__(self, repository: StrategyCardRepository) -> None:
        self.repository = repository

    def create(
        self,
        *,
        track: str,
        platforms: list[str],
        frontstage_roles: list[str],
        content_format: str,
        revenue_path: str,
        known_risks: list[str],
        created_by: str,
        initial_status: StrategyCardStatus | None = None,
        initial_basis: StrategyCardEvidence | None = None,
    ) -> StrategyCardRecord:
        requested_status = initial_status or StrategyCardStatus.OBSERVE
        if requested_status not in {StrategyCardStatus.OBSERVE, StrategyCardStatus.RETAIN}:
            raise ValueError("initial status must be observe or retain")

        normalized_basis = _normalize_evidence(initial_basis) if initial_basis is not None else None
        status = requested_status
        if requested_status == StrategyCardStatus.RETAIN and normalized_basis is None:
            status = StrategyCardStatus.OBSERVE

        draft = StrategyCardDraft(
            track=_required_text(track, "track"),
            platforms=_normalize_text_list(platforms, "platforms"),
            frontstage_roles=_normalize_text_list(frontstage_roles, "frontstage_roles"),
            content_format=_required_text(content_format, "content_format"),
            revenue_path=_required_text(revenue_path, "revenue_path"),
            known_risks=_normalize_text_list(known_risks, "known_risks"),
            latest_result_evidence=None,
            created_by=_required_text(created_by, "created_by"),
            status=status,
            last_transition_reason="created",
            last_transition_basis=normalized_basis if status == StrategyCardStatus.RETAIN else None,
            last_transition_by=_required_text(created_by, "created_by"),
        )
        return self.repository.create(draft)

    def update(
        self,
        card_no: str,
        *,
        track: str | None = None,
        platforms: list[str] | None = None,
        frontstage_roles: list[str] | None = None,
        content_format: str | None = None,
        revenue_path: str | None = None,
        known_risks: list[str] | None = None,
        latest_result_evidence: StrategyCardEvidence | None = None,
        updated_by: str,
        reason: str,
    ) -> StrategyCardRecord:
        _required_text(updated_by, "updated_by")
        _required_text(reason, "reason")
        changes: dict[str, Any] = {"updated_at": _utc_now()}
        if track is not None:
            changes["track"] = _required_text(track, "track")
        if platforms is not None:
            changes["platforms"] = _normalize_text_list(platforms, "platforms")
        if frontstage_roles is not None:
            changes["frontstage_roles"] = _normalize_text_list(frontstage_roles, "frontstage_roles")
        if content_format is not None:
            changes["content_format"] = _required_text(content_format, "content_format")
        if revenue_path is not None:
            changes["revenue_path"] = _required_text(revenue_path, "revenue_path")
        if known_risks is not None:
            changes["known_risks"] = _normalize_text_list(known_risks, "known_risks")
        if latest_result_evidence is not None:
            changes["latest_result_evidence"] = _normalize_evidence(latest_result_evidence)
        return self.repository.update(card_no, **changes)

    def get_detail(self, card_no: str) -> StrategyCardRecord:
        return self.repository.get_by_card_no(card_no)

    def list_by_statuses(self, statuses: tuple[StrategyCardStatus, ...]) -> tuple[StrategyCardRecord, ...]:
        return tuple(self.repository.list_by_statuses(statuses))

    def list_all(self) -> tuple[StrategyCardRecord, ...]:
        return tuple(self.repository.list_all())

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        return self.repository.list_history(card_no)

    def transition(
        self,
        card_no: str,
        *,
        to_status: StrategyCardStatus,
        reason: str,
        basis: StrategyCardEvidence | None,
        changed_by: str,
    ) -> StrategyTransitionResult:
        card = self.repository.get_by_card_no(card_no)
        timestamp = _utc_now()
        normalized_reason = _required_text(reason, "reason")
        normalized_changed_by = _required_text(changed_by, "changed_by")
        normalized_basis = _normalize_evidence(basis) if basis is not None else None
        blocking_reason = self._blocking_reason(card.status, to_status, normalized_basis)
        entry = StrategyTransitionEntry(
            from_status=card.status,
            to_status=to_status,
            reason=normalized_reason,
            basis=normalized_basis,
            changed_by=normalized_changed_by,
            changed_at=timestamp,
            blocked=blocking_reason is not None,
            blocking_reason=blocking_reason,
        )
        if blocking_reason is not None:
            history_entry = self.repository.append_history(card_no, entry)
            return StrategyTransitionResult(
                card=card,
                allowed=False,
                blocking_reason=blocking_reason,
                history_entry=history_entry,
            )

        updated, history_entry = self.repository.transition_with_history(
            card_no,
            entry=entry,
            status=to_status,
            latest_result_evidence=self._next_latest_result_evidence(card, to_status, normalized_basis),
            updated_at=timestamp,
            last_transition_at=timestamp,
            last_transition_reason=normalized_reason,
            last_transition_basis=normalized_basis,
            last_transition_by=normalized_changed_by,
        )
        return StrategyTransitionResult(
            card=updated,
            allowed=True,
            blocking_reason=None,
            history_entry=history_entry,
        )

    def _blocking_reason(
        self,
        from_status: StrategyCardStatus,
        to_status: StrategyCardStatus,
        basis: StrategyCardEvidence | None,
    ) -> str | None:
        if from_status == StrategyCardStatus.RETIRED:
            return "retired-is-terminal"
        if to_status == from_status:
            return "status-unchanged"
        allowed_transitions = {
            StrategyCardStatus.OBSERVE: {StrategyCardStatus.RETAIN, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED},
            StrategyCardStatus.RETAIN: {StrategyCardStatus.SCALE, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED},
            StrategyCardStatus.SCALE: {StrategyCardStatus.RETAIN, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED},
            StrategyCardStatus.FROZEN: {StrategyCardStatus.OBSERVE, StrategyCardStatus.RETIRED},
            StrategyCardStatus.RETIRED: set(),
        }
        if to_status not in allowed_transitions[from_status]:
            return "invalid-status-transition"
        if to_status == StrategyCardStatus.SCALE and basis is None:
            return "latest-result-evidence-required-for-scale"
        if basis is None:
            return "transition-basis-required"
        if to_status == StrategyCardStatus.SCALE and (
            basis.thirty_day_win_rate is None or basis.thirty_day_profit_contribution is None
        ):
            return "latest-result-evidence-required-for-scale"
        return None

    def _next_latest_result_evidence(
        self,
        card: StrategyCardRecord,
        to_status: StrategyCardStatus,
        basis: StrategyCardEvidence | None,
    ) -> StrategyCardEvidence | None:
        if to_status == StrategyCardStatus.SCALE and basis is not None:
            return basis
        return card.latest_result_evidence


def _normalize_text_list(values: list[str], field_name: str) -> tuple[str, ...]:
    if not values:
        raise ValueError(f"{field_name} must not be empty")
    normalized = tuple(_required_text(value, field_name) for value in values)
    return normalized


def _normalize_evidence(evidence: StrategyCardEvidence) -> StrategyCardEvidence:
    return StrategyCardEvidence(
        source_type=_required_text(evidence.source_type, "source_type"),
        source_ref=_required_text(evidence.source_ref, "source_ref"),
        summary=_required_text(evidence.summary, "summary"),
        thirty_day_win_rate=evidence.thirty_day_win_rate,
        thirty_day_profit_contribution=evidence.thirty_day_profit_contribution,
    )


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)