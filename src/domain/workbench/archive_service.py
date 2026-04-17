from __future__ import annotations

from typing import Protocol

from src.domain.experiment.models import ExperimentRecord
from src.domain.replay.models import ReplayDetail
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardRecord, StrategyCardStatus, StrategyTransitionEntry
from src.domain.workbench.models import (
    StrategyArchiveCategory,
    StrategyArchiveDetail,
    StrategyArchiveSummary,
    WorkbenchViewKey,
)
from src.domain.workbench.service import WorkbenchService


class StrategyArchiveGateway(Protocol):
    def list_all(self) -> list[StrategyCardRecord] | tuple[StrategyCardRecord, ...]:
        ...

    def get_detail(self, card_no: str) -> StrategyCardRecord:
        ...

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        ...


class ReplayGateway(Protocol):
    def get_strategy_replay(self, card_no: str) -> ReplayDetail:
        ...


class ExperimentArchiveGateway(Protocol):
    def list_by_strategy_card_ref(self, strategy_card_ref: str) -> list[ExperimentRecord] | tuple[ExperimentRecord, ...]:
        ...


class WorkbenchArchiveService:
    _HIGH_PERFORMANCE_MIN_WIN_RATE = 0.55
    _HIGH_PERFORMANCE_MIN_PROFIT = 0.0

    def __init__(
        self,
        *,
        workbench_service: WorkbenchService,
        strategy_gateway: StrategyArchiveGateway,
        replay_gateway: ReplayGateway,
        experiment_gateway: ExperimentArchiveGateway,
    ) -> None:
        self.workbench_service = workbench_service
        self.strategy_gateway = strategy_gateway
        self.replay_gateway = replay_gateway
        self.experiment_gateway = experiment_gateway

    def list_archive_records(
        self,
        *,
        user_id: str,
        category: StrategyArchiveCategory | str | None = None,
        query: str | None = None,
    ) -> tuple[StrategyArchiveSummary, ...]:
        self._require_archive_access(user_id)
        target_category = _optional_category(category)
        query_text = query.strip().lower() if isinstance(query, str) and query.strip() else None
        rows: list[StrategyArchiveSummary] = []
        for card in self.strategy_gateway.list_all():
            for derived_category in self._categories_for(card):
                summary = self._summary_for(card, derived_category)
                if target_category is not None and summary.category != target_category:
                    continue
                if query_text is not None and not self._matches_query(summary, query_text):
                    continue
                rows.append(summary)
        rows.sort(key=lambda item: (item.category.value, item.updated_at, item.card_no), reverse=True)
        return tuple(rows)

    def get_archive_detail(
        self,
        *,
        user_id: str,
        record_no: str,
    ) -> StrategyArchiveDetail:
        self._require_archive_access(user_id)
        category, card_no = _parse_record_no(record_no)
        card = self.strategy_gateway.get_detail(card_no)
        categories = self._categories_for(card)
        if category not in categories:
            raise LookupError(f"archive record not found: {record_no}")
        experiments = self.experiment_gateway.list_by_strategy_card_ref(card.card_no)
        replay = self.replay_gateway.get_strategy_replay(card.card_no)
        return StrategyArchiveDetail(
            summary=self._summary_for(card, category),
            latest_result_evidence=card.latest_result_evidence,
            transition_history=tuple(self.strategy_gateway.list_history(card.card_no)),
            replay=replay,
            associated_experiment_refs=tuple(experiment.experiment_no for experiment in experiments),
        )

    def _require_archive_access(self, user_id: str) -> None:
        if not self.workbench_service.can_access_view(user_id, WorkbenchViewKey.ARCHIVE_STAGE):
            raise PermissionError("workbench-view-access-denied")

    def _categories_for(self, card: StrategyCardRecord) -> tuple[StrategyArchiveCategory, ...]:
        categories: list[StrategyArchiveCategory] = []
        if card.status in {StrategyCardStatus.RETAIN, StrategyCardStatus.SCALE}:
            categories.append(StrategyArchiveCategory.CURRENT_MAIN)
        if card.status == StrategyCardStatus.FROZEN:
            categories.append(StrategyArchiveCategory.FROZEN)
        if card.status == StrategyCardStatus.RETIRED:
            categories.append(StrategyArchiveCategory.RETIRED)
        if card.status in {StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED} and self._is_historical_high_performance(card):
            categories.append(StrategyArchiveCategory.HISTORICAL_HIGH_PERFORMANCE)
        return tuple(categories)

    def _is_historical_high_performance(self, card: StrategyCardRecord) -> bool:
        evidence = self._archive_evidence(card)
        if evidence is None:
            return False
        if evidence.thirty_day_win_rate is None or evidence.thirty_day_profit_contribution is None:
            return False
        return (
            evidence.thirty_day_win_rate >= self._HIGH_PERFORMANCE_MIN_WIN_RATE
            and evidence.thirty_day_profit_contribution > self._HIGH_PERFORMANCE_MIN_PROFIT
        )

    def _summary_for(self, card: StrategyCardRecord, category: StrategyArchiveCategory) -> StrategyArchiveSummary:
        evidence = self._archive_evidence(card)
        recent_result = evidence.summary if evidence is not None else card.last_transition_reason
        return StrategyArchiveSummary(
            record_no=_record_no(category, card.card_no),
            category=category,
            card_no=card.card_no,
            track=card.track,
            strategy_status=card.status.value,
            updated_at=card.updated_at,
            last_transition_reason=card.last_transition_reason,
            recent_result=recent_result,
            replay_ref=card.card_no,
        )

    def _archive_evidence(self, card: StrategyCardRecord) -> StrategyCardEvidence | None:
        return card.latest_result_evidence or card.last_transition_basis

    def _matches_query(self, summary: StrategyArchiveSummary, query: str) -> bool:
        haystack = " ".join(
            [
                summary.record_no.lower(),
                summary.card_no.lower(),
                summary.track.lower(),
                summary.category.value.lower(),
                summary.strategy_status.lower(),
                summary.last_transition_reason.lower(),
                (summary.recent_result or "").lower(),
            ]
        )
        return query in haystack


def _optional_category(value: StrategyArchiveCategory | str | None) -> StrategyArchiveCategory | None:
    if value is None:
        return None
    if isinstance(value, StrategyArchiveCategory):
        return value
    return StrategyArchiveCategory(str(value).strip())


def _record_no(category: StrategyArchiveCategory, card_no: str) -> str:
    return f"{category.value}:{card_no}"


def _parse_record_no(record_no: str) -> tuple[StrategyArchiveCategory, str]:
    if not isinstance(record_no, str) or ":" not in record_no:
        raise ValueError("archive record_no must be '<category>:<card_no>'")
    category, card_no = record_no.split(":", 1)
    if not card_no.strip():
        raise ValueError("archive card_no is required")
    return StrategyArchiveCategory(category.strip()), card_no.strip()