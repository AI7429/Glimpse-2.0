from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.strategy.models import (
    StrategyCardDraft,
    StrategyCardEvidence,
    StrategyCardRecord,
    StrategyCardStatus,
    StrategyTransitionEntry,
)
from src.domain.strategy.service import StrategyCardService


class InMemoryStrategyRepository:
    def __init__(self) -> None:
        self.sequence = 0
        self.records: dict[str, StrategyCardRecord] = {}
        self.histories: dict[str, list[StrategyTransitionEntry]] = {}

    def create(self, draft: StrategyCardDraft) -> StrategyCardRecord:
        self.sequence += 1
        now = datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc)
        record = StrategyCardRecord(
            id=f"strategy-id-{self.sequence}",
            card_no=f"STR-{self.sequence:04d}",
            track=draft.track,
            platforms=draft.platforms,
            frontstage_roles=draft.frontstage_roles,
            content_format=draft.content_format,
            revenue_path=draft.revenue_path,
            known_risks=draft.known_risks,
            latest_result_evidence=draft.latest_result_evidence,
            status=draft.status,
            created_by=draft.created_by,
            created_at=now,
            updated_at=now,
            last_transition_at=now,
            last_transition_reason=draft.last_transition_reason,
            last_transition_basis=draft.last_transition_basis,
            last_transition_by=draft.last_transition_by,
        )
        self.records[record.card_no] = record
        self.histories[record.card_no] = []
        return record

    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        return self.records[card_no]

    def update(self, card_no: str, **changes: object) -> StrategyCardRecord:
        record = self.records[card_no]
        updated = replace(record, **changes)
        self.records[card_no] = updated
        return updated

    def append_history(self, card_no: str, entry: StrategyTransitionEntry) -> StrategyTransitionEntry:
        self.histories.setdefault(card_no, []).append(entry)
        return entry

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
        history_entry = self.append_history(card_no, entry)
        updated = self.update(
            card_no,
            status=status,
            latest_result_evidence=latest_result_evidence,
            updated_at=updated_at,
            last_transition_at=last_transition_at,
            last_transition_reason=last_transition_reason,
            last_transition_basis=last_transition_basis,
            last_transition_by=last_transition_by,
        )
        return updated, history_entry

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        return list(self.histories.get(card_no, []))


class StrategyCardServiceUnitTests(unittest.TestCase):
    def test_transition_failure_does_not_leave_history_without_state_change(self) -> None:
        class FailingTransitionRepository(InMemoryStrategyRepository):
            def transition_with_history(self, card_no: str, **kwargs):
                raise RuntimeError("transition write failed")

        repository = FailingTransitionRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="growth",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-0",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-0",
                summary="retain approved",
                thirty_day_win_rate=0.4,
                thirty_day_profit_contribution=300.0,
            ),
        )

        with self.assertRaisesRegex(RuntimeError, "transition write failed"):
            service.transition(
                card.card_no,
                to_status=StrategyCardStatus.FROZEN,
                reason="freeze",
                basis=StrategyCardEvidence(
                    source_type="manual-review",
                    source_ref="review-freeze",
                    summary="freeze approved",
                ),
                changed_by="operator-0",
            )

        self.assertEqual(repository.list_history(card.card_no), [])
        self.assertEqual(repository.get_by_card_no(card.card_no).status, StrategyCardStatus.RETAIN)

    def test_create_defaults_to_observe_without_initial_basis(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)

        card = service.create(
            track="short-video-growth",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-1",
        )

        self.assertEqual(card.card_no, "STR-0001")
        self.assertEqual(card.status, StrategyCardStatus.OBSERVE)
        self.assertIsNone(card.last_transition_basis)
        self.assertIsNone(card.latest_result_evidence)

    def test_create_retain_request_without_basis_falls_back_to_observe(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)

        card = service.create(
            track="short-video-growth",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-1",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=None,
        )

        self.assertEqual(card.status, StrategyCardStatus.OBSERVE)
        self.assertIsNone(card.last_transition_basis)
        self.assertIsNone(card.latest_result_evidence)

    def test_create_can_start_as_retain_when_structured_basis_present(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        basis = StrategyCardEvidence(
            source_type="manual-review",
            source_ref="review-1",
            summary="manual approval for retain",
            thirty_day_win_rate=0.42,
            thirty_day_profit_contribution=1180.0,
        )

        card = service.create(
            track="search-expansion",
            platforms=["xhs"],
            frontstage_roles=["retention"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["account-fatigue"],
            created_by="operator-2",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=basis,
        )

        self.assertEqual(card.status, StrategyCardStatus.RETAIN)
        self.assertEqual(card.last_transition_basis, basis)
        self.assertIsNone(card.latest_result_evidence)

    def test_all_allowed_transitions_succeed_with_required_basis(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        allowed_transitions = {
            StrategyCardStatus.OBSERVE: (StrategyCardStatus.RETAIN, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED),
            StrategyCardStatus.RETAIN: (StrategyCardStatus.SCALE, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED),
            StrategyCardStatus.SCALE: (StrategyCardStatus.RETAIN, StrategyCardStatus.FROZEN, StrategyCardStatus.RETIRED),
            StrategyCardStatus.FROZEN: (StrategyCardStatus.OBSERVE, StrategyCardStatus.RETIRED),
        }

        for from_status, targets in allowed_transitions.items():
            for to_status in targets:
                with self.subTest(from_status=from_status, to_status=to_status):
                    repository_case = InMemoryStrategyRepository()
                    service_case = StrategyCardService(repository_case)
                    card = repository_case.create(
                        StrategyCardDraft(
                            track="transition-track",
                            platforms=("douyin",),
                            frontstage_roles=("acquisition",),
                            content_format="video",
                            revenue_path="ads",
                            known_risks=("policy",),
                            latest_result_evidence=None,
                            created_by="operator-matrix",
                            status=from_status,
                            last_transition_reason="seeded",
                            last_transition_basis=None,
                            last_transition_by="operator-matrix",
                        )
                    )
                    evidence = StrategyCardEvidence(
                        source_type="manual-review" if to_status != StrategyCardStatus.SCALE else "critic",
                        source_ref=f"{from_status.value}-to-{to_status.value}",
                        summary=f"{from_status.value} to {to_status.value}",
                        thirty_day_win_rate=0.56 if to_status == StrategyCardStatus.SCALE else None,
                        thirty_day_profit_contribution=1800.0 if to_status == StrategyCardStatus.SCALE else None,
                    )

                    result = service_case.transition(
                        card.card_no,
                        to_status=to_status,
                        reason="matrix transition",
                        basis=evidence,
                        changed_by="operator-matrix",
                    )

                    self.assertTrue(result.allowed)
                    self.assertEqual(result.card.status, to_status)
                    self.assertEqual(result.card.card_no, card.card_no)

    def test_transition_to_scale_requires_structured_evidence(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="content-scale",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["platform-volatility"],
            created_by="operator-3",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-2",
                summary="retain basis",
                thirty_day_win_rate=0.3,
                thirty_day_profit_contribution=400.0,
            ),
        )

        result = service.transition(
            card.card_no,
            to_status=StrategyCardStatus.SCALE,
            reason="try scaling",
            basis=None,
            changed_by="operator-3",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.card.status, StrategyCardStatus.RETAIN)
        self.assertEqual(result.blocking_reason, "latest-result-evidence-required-for-scale")
        self.assertTrue(result.history_entry.blocked)

    def test_transition_to_scale_requires_complete_metrics(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="content-scale",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["platform-volatility"],
            created_by="operator-3",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-2",
                summary="retain basis",
                thirty_day_win_rate=0.3,
                thirty_day_profit_contribution=400.0,
            ),
        )

        result = service.transition(
            card.card_no,
            to_status=StrategyCardStatus.SCALE,
            reason="try scaling",
            basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="critic-incomplete",
                summary="missing profit contribution",
                thirty_day_win_rate=0.52,
                thirty_day_profit_contribution=None,
            ),
            changed_by="operator-3",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "latest-result-evidence-required-for-scale")

    def test_non_scale_transition_does_not_overwrite_latest_result_evidence(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="growth",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-6",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-5",
                summary="retain approved",
                thirty_day_win_rate=0.33,
                thirty_day_profit_contribution=500.0,
            ),
        )
        result_evidence = StrategyCardEvidence(
            source_type="critic",
            source_ref="critic-keep",
            summary="latest scale evidence",
            thirty_day_win_rate=0.61,
            thirty_day_profit_contribution=2500.0,
        )
        card = service.update(
            card.card_no,
            latest_result_evidence=result_evidence,
            updated_by="operator-6",
            reason="sync latest result evidence",
        )

        result = service.transition(
            card.card_no,
            to_status=StrategyCardStatus.FROZEN,
            reason="freeze on risk",
            basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-freeze",
                summary="risk spike",
                thirty_day_win_rate=None,
                thirty_day_profit_contribution=None,
            ),
            changed_by="operator-6",
        )

        self.assertTrue(result.allowed)
        self.assertEqual(result.card.latest_result_evidence, result_evidence)
        self.assertEqual(result.card.last_transition_basis.source_ref, "review-freeze")

    def test_retired_state_cannot_return_to_mainline(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="retired-strategy",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-4",
        )
        service.transition(
            card.card_no,
            to_status=StrategyCardStatus.RETIRED,
            reason="retire",
            basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="critic-1",
                summary="negative trend",
                thirty_day_win_rate=0.05,
                thirty_day_profit_contribution=-20.0,
            ),
            changed_by="operator-4",
        )

        result = service.transition(
            card.card_no,
            to_status=StrategyCardStatus.RETAIN,
            reason="bring back",
            basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-3",
                summary="attempted recovery",
                thirty_day_win_rate=0.2,
                thirty_day_profit_contribution=100.0,
            ),
            changed_by="operator-4",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.blocking_reason, "retired-is-terminal")
        self.assertEqual(result.card.status, StrategyCardStatus.RETIRED)

    def test_successful_transition_updates_current_status_without_editing_history_order(self) -> None:
        repository = InMemoryStrategyRepository()
        service = StrategyCardService(repository)
        card = service.create(
            track="growth",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-5",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-4",
                summary="retain approved",
                thirty_day_win_rate=0.33,
                thirty_day_profit_contribution=500.0,
            ),
        )
        evidence = StrategyCardEvidence(
            source_type="critic",
            source_ref="critic-2",
            summary="positive 30d trend",
            thirty_day_win_rate=0.61,
            thirty_day_profit_contribution=2500.0,
        )

        result = service.transition(
            card.card_no,
            to_status=StrategyCardStatus.SCALE,
            reason="scale now",
            basis=evidence,
            changed_by="operator-5",
        )

        self.assertTrue(result.allowed)
        self.assertEqual(result.card.status, StrategyCardStatus.SCALE)
        self.assertEqual(result.card.last_transition_basis, evidence)
        self.assertEqual(result.card.latest_result_evidence, evidence)
        self.assertEqual(result.card.card_no, card.card_no)
        self.assertEqual(len(service.list_history(card.card_no)), 1)
        self.assertEqual(service.list_history(card.card_no)[0].to_status, StrategyCardStatus.SCALE)


if __name__ == "__main__":
    unittest.main()