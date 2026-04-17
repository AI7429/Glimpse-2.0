from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.replay.models import ReplayDetail, ReplaySubjectType, ReplayTrustState
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardRecord, StrategyCardStatus, StrategyTransitionEntry
from src.domain.workbench import (
    StrategyArchiveCategory,
    WorkbenchArchiveService,
    WorkbenchRole,
    WorkbenchService,
    WorkbenchUserRoleAssignment,
)


class InMemoryWorkbenchRepository:
    def __init__(self) -> None:
        self.assignments: dict[str, WorkbenchUserRoleAssignment] = {}

    def assign_role(self, *, user_id, role, assigned_by, assigned_at=None):
        assignment = WorkbenchUserRoleAssignment(
            user_id=user_id,
            role=role if isinstance(role, WorkbenchRole) else WorkbenchRole(role),
            assigned_by=assigned_by,
            assigned_at=assigned_at or _at(1),
        )
        self.assignments[user_id] = assignment
        return assignment

    def get_role_assignment(self, user_id: str) -> WorkbenchUserRoleAssignment:
        if user_id not in self.assignments:
            raise LookupError(user_id)
        return self.assignments[user_id]

    def list_role_assignments(self):
        return list(self.assignments.values())


class FakeStrategyGateway:
    def __init__(self) -> None:
        self.cards = {
            "STR-0001": _card("STR-0001", StrategyCardStatus.RETAIN, "retain stable", evidence=_evidence("main", 0.62, 120.0)),
            "STR-0002": _card("STR-0002", StrategyCardStatus.FROZEN, "freeze risk", evidence=_evidence("winner", 0.71, 230.0)),
            "STR-0003": _card("STR-0003", StrategyCardStatus.RETIRED, "retire outdated", evidence=_evidence("legacy", 0.59, 88.0)),
        }

    def list_all(self):
        return list(self.cards.values())

    def get_detail(self, card_no: str):
        return self.cards[card_no]

    def list_history(self, card_no: str):
        card = self.cards[card_no]
        return [
            StrategyTransitionEntry(
                from_status=StrategyCardStatus.OBSERVE,
                to_status=card.status,
                reason=card.last_transition_reason,
                basis=card.last_transition_basis,
                changed_by="operator-1",
                changed_at=card.last_transition_at,
                blocked=False,
            )
        ]


class FakeReplayGateway:
    def get_strategy_replay(self, card_no: str):
        return ReplayDetail(
            subject_type=ReplaySubjectType.STRATEGY,
            subject_id=card_no,
            window_start=_at(1),
            window_end=_at(2),
            final_state="final",
            trust_state=ReplayTrustState.AUDIT_READY,
            semantic_markers=(),
            events=(),
        )


class FakeExperimentGateway:
    def list_by_strategy_card_ref(self, strategy_card_ref: str):
        return []


class WorkbenchArchiveServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        repository = InMemoryWorkbenchRepository()
        self.workbench_service = WorkbenchService(repository)
        self.workbench_service.assign_role(user_id="observer-1", role=WorkbenchRole.OBSERVER, assigned_by="system")
        self.archive_service = WorkbenchArchiveService(
            workbench_service=self.workbench_service,
            strategy_gateway=FakeStrategyGateway(),
            replay_gateway=FakeReplayGateway(),
            experiment_gateway=FakeExperimentGateway(),
        )

    def test_archive_categories_are_derived_from_status_and_evidence(self) -> None:
        rows = self.archive_service.list_archive_records(user_id="observer-1")
        pairs = {(row.card_no, row.category) for row in rows}

        self.assertIn(("STR-0001", StrategyArchiveCategory.CURRENT_MAIN), pairs)
        self.assertIn(("STR-0002", StrategyArchiveCategory.FROZEN), pairs)
        self.assertIn(("STR-0002", StrategyArchiveCategory.HISTORICAL_HIGH_PERFORMANCE), pairs)
        self.assertIn(("STR-0003", StrategyArchiveCategory.RETIRED), pairs)
        self.assertIn(("STR-0003", StrategyArchiveCategory.HISTORICAL_HIGH_PERFORMANCE), pairs)

    def test_retired_search_excludes_current_main_and_keeps_replay_ref(self) -> None:
        retired = self.archive_service.list_archive_records(
            user_id="observer-1",
            category=StrategyArchiveCategory.RETIRED,
            query="outdated",
        )
        current_main = self.archive_service.list_archive_records(
            user_id="observer-1",
            category=StrategyArchiveCategory.CURRENT_MAIN,
        )
        detail = self.archive_service.get_archive_detail(
            user_id="observer-1",
            record_no="retired:STR-0003",
        )

        self.assertEqual([row.card_no for row in retired], ["STR-0003"])
        self.assertNotIn("STR-0003", [row.card_no for row in current_main])
        self.assertEqual(detail.summary.replay_ref, "STR-0003")
        self.assertEqual(detail.summary.last_transition_reason, "retire outdated")
        self.assertEqual(detail.replay.subject_id, "STR-0003")


def _card(card_no: str, status: StrategyCardStatus, reason: str, *, evidence: StrategyCardEvidence | None) -> StrategyCardRecord:
    base = StrategyCardRecord(
        id=f"id-{card_no}",
        card_no=card_no,
        track=f"track-{card_no}",
        platforms=("douyin",),
        frontstage_roles=("host",),
        content_format="video",
        revenue_path="ads",
        known_risks=("policy",),
        latest_result_evidence=evidence,
        status=status,
        created_by="operator-1",
        created_at=_at(1),
        updated_at=_at(2),
        last_transition_at=_at(2),
        last_transition_reason=reason,
        last_transition_basis=evidence,
        last_transition_by="operator-1",
    )
    return base


def _evidence(ref: str, win_rate: float, profit: float) -> StrategyCardEvidence:
    return StrategyCardEvidence(
        source_type="critic",
        source_ref=ref,
        summary=f"{ref} summary",
        thirty_day_win_rate=win_rate,
        thirty_day_profit_contribution=profit,
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()