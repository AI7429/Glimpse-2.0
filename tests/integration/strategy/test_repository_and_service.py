from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus
from src.domain.strategy.service import StrategyCardService
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository


class StrategyCardRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = StrategyCardRepository(self.connection)
        self.repository.initialize_schema()
        self.ledger_repository = LedgerRepository(self.connection)
        self.service = StrategyCardService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_create_persists_stable_number_and_default_observe_status(self) -> None:
        first = self.service.create(
            track="track-a",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-1",
        )
        second = self.service.create(
            track="track-b",
            platforms=["xhs"],
            frontstage_roles=["retention"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["platform-shift"],
            created_by="operator-2",
        )

        self.assertEqual(first.card_no, "STR-0001")
        self.assertEqual(first.status, StrategyCardStatus.OBSERVE)
        self.assertEqual(second.card_no, "STR-0002")

    def test_blocked_and_successful_transitions_are_both_auditable(self) -> None:
        card = self.service.create(
            track="track-c",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-3",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-1",
                summary="retain approved",
                thirty_day_win_rate=0.31,
                thirty_day_profit_contribution=300.0,
            ),
        )

        blocked = self.service.transition(
            card.card_no,
            to_status=StrategyCardStatus.SCALE,
            reason="scale without basis",
            basis=None,
            changed_by="operator-3",
        )
        successful = self.service.transition(
            card.card_no,
            to_status=StrategyCardStatus.FROZEN,
            reason="freeze on risk",
            basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-2",
                summary="freeze requested",
                thirty_day_win_rate=0.2,
                thirty_day_profit_contribution=80.0,
            ),
            changed_by="operator-3",
        )
        history = self.service.list_history(card.card_no)

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "latest-result-evidence-required-for-scale")
        self.assertTrue(history[0].blocked)
        self.assertEqual(history[0].blocking_reason, "latest-result-evidence-required-for-scale")
        self.assertTrue(successful.allowed)
        self.assertEqual(successful.card.status, StrategyCardStatus.FROZEN)
        self.assertEqual([entry.blocked for entry in history], [True, False])

    def test_non_scale_transition_preserves_existing_latest_result_evidence(self) -> None:
        card = self.service.create(
            track="track-e",
            platforms=["douyin"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-5",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-5",
                summary="retain approved",
                thirty_day_win_rate=0.31,
                thirty_day_profit_contribution=300.0,
            ),
        )
        preserved_evidence = StrategyCardEvidence(
            source_type="critic",
            source_ref="critic-5",
            summary="latest result evidence",
            thirty_day_win_rate=0.66,
            thirty_day_profit_contribution=1800.0,
        )
        self.service.update(
            card.card_no,
            latest_result_evidence=preserved_evidence,
            updated_by="operator-5",
            reason="sync latest result evidence",
        )

        result = self.service.transition(
            card.card_no,
            to_status=StrategyCardStatus.FROZEN,
            reason="freeze due to policy drift",
            basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-freeze",
                summary="freeze requested",
                thirty_day_win_rate=None,
                thirty_day_profit_contribution=None,
            ),
            changed_by="operator-5",
        )

        self.assertTrue(result.allowed)
        self.assertEqual(result.card.latest_result_evidence, preserved_evidence)
        self.assertEqual(result.card.last_transition_basis.source_ref, "review-freeze")

    def test_retired_cards_cannot_transition_back_to_retain(self) -> None:
        card = self.service.create(
            track="track-d",
            platforms=["xhs"],
            frontstage_roles=["retention"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["market-change"],
            created_by="operator-4",
        )
        self.service.transition(
            card.card_no,
            to_status=StrategyCardStatus.RETIRED,
            reason="retire strategy",
            basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="critic-3",
                summary="retire suggested",
                thirty_day_win_rate=0.02,
                thirty_day_profit_contribution=-50.0,
            ),
            changed_by="operator-4",
        )

        result = self.service.transition(
            card.card_no,
            to_status=StrategyCardStatus.RETAIN,
            reason="recover",
            basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-3",
                summary="attempt return",
                thirty_day_win_rate=0.4,
                thirty_day_profit_contribution=300.0,
            ),
            changed_by="operator-4",
        )

        self.assertFalse(result.allowed)
        self.assertEqual(result.card.status, StrategyCardStatus.RETIRED)
        self.assertEqual(result.blocking_reason, "retired-is-terminal")


if __name__ == "__main__":
    unittest.main()