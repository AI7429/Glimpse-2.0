from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.ceu.ledger_summary import LedgerBackedCEUSummaryProvider
from src.domain.ceu.models import CEUStatus
from src.domain.ceu.relationships import CEUStrategyRelationshipService
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus
from src.domain.strategy.service import StrategyCardService
from src.domain.ceu.service import CEUService
from src.domain.ledger.models import LedgerEntryDraft
from src.infrastructure.persistence.ceu.repository import CEURepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository


class FailingSummarySyncCEURepository(CEURepository):
    def _sync_relationship_summary_in_transaction(self, cursor: sqlite3.Cursor, ceu_no: str) -> None:
        raise RuntimeError("summary sync failed")


class CEURepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.ceu_repository = CEURepository(self.connection)
        self.ceu_repository.initialize_schema()
        self.ledger_repository = LedgerRepository(self.connection)
        self.strategy_repository = StrategyCardRepository(self.connection)
        self.summary_provider = LedgerBackedCEUSummaryProvider(self.ledger_repository)
        self.service = CEUService(
            self.ceu_repository,
            self.summary_provider,
            strategy_reader=self.strategy_repository,
            association_repository=self.ceu_repository,
            governance_default_owner="governance-default",
            remediation_window=timedelta(days=2),
        )
        self.strategy_service = StrategyCardService(self.strategy_repository)
        self.relationship_service = CEUStrategyRelationshipService(
            ceu_repository=self.ceu_repository,
            strategy_repository=self.strategy_repository,
            association_repository=self.ceu_repository,
            ceu_service=self.service,
            ceu_summary_provider=self.summary_provider,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_create_assigns_stable_human_readable_number(self) -> None:
        first = self.service.create(
            hypothesis="test one",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-a"}],
            relationship_summary={"strategy_card_refs": ["STR-0001"]},
            owner="owner-1",
            created_by="owner-1",
        )
        second = self.service.create(
            hypothesis="test two",
            parent_asset_ref="asset-2",
            target_frontstage="retention",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-b"}],
            relationship_summary={"strategy_card_refs": ["STR-0002"]},
            owner="owner-2",
            created_by="owner-2",
        )

        self.assertEqual(first.ceu_no, "CEU-0001")
        self.assertEqual(second.ceu_no, "CEU-0002")

    def test_archived_ceu_is_filtered_from_candidates_but_detail_uses_ledger_summary(self) -> None:
        ceu = self.service.create(
            hypothesis="ledger-backed ceu",
            parent_asset_ref="asset-3",
            target_frontstage="monetization",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-c"}],
            relationship_summary={"strategy_card_refs": ["STR-0003"]},
            owner="owner-3",
            created_by="owner-3",
        )
        self._create_operating_entry(
            ceu.ceu_no,
            {
                "event": "daily_metrics",
                "amount": 120.0,
                "resource": "revenue",
                "date": "2026-04-16",
                "platform": "douyin",
                "ceu_id": ceu.ceu_no,
                "revenue": 120.0,
                "labor_hours": 2.5,
            },
        )
        self._create_risk_entry(
            ceu.ceu_no,
            {
                "risk_event": "policy_warning",
                "severity": "medium",
                "date": "2026-04-16",
                "platform": "douyin",
                "account": "main-account",
                "risk_type": "warning",
            },
        )
        self.service.archive(ceu.ceu_no, changed_by="owner-3", reason="pause")

        candidates = self.service.list_default_candidates()
        detail = self.service.get_detail(ceu.ceu_no)

        self.assertEqual(candidates, [])
        self.assertEqual(detail.ceu.status, CEUStatus.ARCHIVED)
        self.assertEqual(detail.performance_summary["revenue_total"], 120.0)
        self.assertEqual(detail.labor_summary["labor_hours_total"], 2.5)
        self.assertEqual(detail.risk_summary["latest_risk_level"], "medium")

    def test_restore_failure_records_missing_items_and_successful_retry_keeps_same_number(self) -> None:
        ceu = self.service.create(
            hypothesis="restore ceu",
            parent_asset_ref="asset-4",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-d"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="owner-4",
        )
        self.service.archive(ceu.ceu_no, changed_by="owner-4", reason="pause")

        failed = self.service.request_restore(ceu.ceu_no, requested_by="owner-4", reason="resume")

        self.assertFalse(failed.restored)
        self.assertEqual(failed.ceu.status, CEUStatus.NEEDS_COMPLETION)
        self.assertIsNone(failed.ceu.owner)
        self.assertEqual(failed.responsible_party, "governance-default")
        self.assertIn("strategy-card-association-missing", failed.missing_items)
        self.assertIn("risk-summary-missing", failed.missing_items)

        card = self.strategy_service.create(
            track="restore-track",
            platforms=["xhs"],
            frontstage_roles=["acquisition"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="owner-4",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-restore",
                summary="retain approved",
                thirty_day_win_rate=0.32,
                thirty_day_profit_contribution=210.0,
            ),
        )
        self.relationship_service.associate(
            ceu.ceu_no,
            card.card_no,
            associated_by="owner-4",
            association_reason="attach strategy",
        )
        self.service.update(
            ceu.ceu_no,
            owner="owner-4",
            updated_by="owner-4",
            reason="assign owner",
        )
        self._create_risk_entry(
            ceu.ceu_no,
            {
                "risk_event": "risk_synced",
                "severity": "low",
                "date": "2026-04-16",
                "platform": "xhs",
                "account": "main-account",
                "risk_type": "stable",
            },
        )

        restored = self.service.request_restore(ceu.ceu_no, requested_by="owner-4", reason="resume after remediation")

        self.assertTrue(restored.restored)
        self.assertEqual(restored.ceu.status, CEUStatus.ACTIVE)
        self.assertEqual(restored.ceu.ceu_no, ceu.ceu_no)

    def test_governance_check_escalates_overdue_records_idempotently(self) -> None:
        ceu = self.service.create(
            hypothesis="governance ceu",
            parent_asset_ref="asset-5",
            target_frontstage="retention",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-e"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="owner-5",
        )
        self.service.archive(ceu.ceu_no, changed_by="owner-5", reason="pause")
        failed = self.service.request_restore(ceu.ceu_no, requested_by="owner-5", reason="resume")
        overdue_point = failed.review_due_at + timedelta(hours=1)

        first = self.service.run_governance_check(as_of=overdue_point)
        second = self.service.run_governance_check(as_of=overdue_point + timedelta(days=1))
        queue = self.service.list_governance_queue()

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].status, CEUStatus.NEEDS_GOVERNANCE)
        self.assertEqual(first[0].governance.governance_priority, "high")
        self.assertEqual(len(second), 0)
        self.assertEqual(queue[0].ceu_no, ceu.ceu_no)
        self.assertEqual(queue[0].status, CEUStatus.NEEDS_GOVERNANCE)

    def test_failed_restore_keeps_escalated_records_in_governance_queue(self) -> None:
        ceu = self.service.create(
            hypothesis="retry escalated ceu",
            parent_asset_ref="asset-6",
            target_frontstage="retention",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-f"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="owner-6",
        )
        self.service.archive(ceu.ceu_no, changed_by="owner-6", reason="pause")
        failed = self.service.request_restore(ceu.ceu_no, requested_by="owner-6", reason="resume")
        overdue_point = failed.review_due_at + timedelta(hours=1)
        escalated = self.service.run_governance_check(as_of=overdue_point)[0]

        retried = self.service.request_restore(ceu.ceu_no, requested_by="owner-6", reason="retry restore")

        self.assertFalse(retried.restored)
        self.assertEqual(retried.ceu.status, CEUStatus.NEEDS_GOVERNANCE)
        self.assertEqual(retried.ceu.governance.governance_priority, "high")
        self.assertEqual(retried.ceu.governance.escalated_at, escalated.governance.escalated_at)
        self.assertIsNone(retried.ceu.owner)

    def test_relationship_service_supports_bidirectional_queries_and_summary_sync(self) -> None:
        ceu = self.service.create(
            hypothesis="relationship ceu",
            parent_asset_ref="asset-7",
            target_frontstage="retention",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-g"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-7",
            created_by="owner-7",
        )
        self._create_operating_entry(
            ceu.ceu_no,
            {
                "event": "daily_metrics",
                "amount": 240.0,
                "resource": "revenue",
                "date": "2026-04-16",
                "platform": "douyin",
                "ceu_id": ceu.ceu_no,
                "revenue": 240.0,
                "labor_hours": 3.0,
            },
        )
        self._create_risk_entry(
            ceu.ceu_no,
            {
                "risk_event": "policy_warning",
                "severity": "low",
                "date": "2026-04-16",
                "platform": "douyin",
                "account": "main-account",
                "risk_type": "watch",
            },
        )
        card = self.strategy_service.create(
            track="growth",
            platforms=["douyin"],
            frontstage_roles=["retention"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="owner-7",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="manual-review",
                source_ref="review-7",
                summary="retain approved",
                thirty_day_win_rate=0.28,
                thirty_day_profit_contribution=420.0,
            ),
        )

        self.relationship_service.associate(
            ceu.ceu_no,
            card.card_no,
            associated_by="owner-7",
            association_reason="same growth hypothesis",
        )

        ceu_view = self.relationship_service.get_ceu_relationship_detail(ceu.ceu_no)
        strategy_view = self.relationship_service.get_strategy_relationship_detail(card.card_no)
        refreshed = self.ceu_repository.get_by_ceu_no(ceu.ceu_no)

        self.assertEqual(len(ceu_view.associated_strategies), 1)
        self.assertEqual(ceu_view.associated_strategies[0].card_no, card.card_no)
        self.assertEqual(ceu_view.associated_strategies[0].association_reason, "same growth hypothesis")
        self.assertIsNotNone(ceu_view.associated_strategies[0].associated_at)
        self.assertTrue(ceu_view.association_completeness.has_valid_association)
        self.assertEqual(len(strategy_view.associated_ceus), 1)
        self.assertEqual(strategy_view.associated_ceus[0].ceu_no, ceu.ceu_no)
        self.assertEqual(strategy_view.associated_ceus[0].association_reason, "same growth hypothesis")
        self.assertEqual(strategy_view.associated_ceus[0].performance_summary["revenue_total"], 240.0)
        self.assertEqual(refreshed.relationship_summary["strategy_card_refs"], [card.card_no])

    def test_detail_query_reports_missing_association_without_mutating_status(self) -> None:
        ceu = self.service.create(
            hypothesis="read only detail ceu",
            parent_asset_ref="asset-9",
            target_frontstage="retention",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-i"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-9",
            created_by="owner-9",
        )

        detail = self.relationship_service.get_ceu_relationship_detail(ceu.ceu_no)
        refreshed = self.ceu_repository.get_by_ceu_no(ceu.ceu_no)

        self.assertEqual(detail.ceu.status, CEUStatus.ACTIVE)
        self.assertFalse(detail.association_completeness.has_valid_association)
        self.assertEqual(detail.associated_strategies, ())
        self.assertEqual(refreshed.status, CEUStatus.ACTIVE)

    def test_association_and_summary_sync_roll_back_together_on_failure(self) -> None:
        failing_repository = FailingSummarySyncCEURepository(self.connection)
        service = CEUService(
            failing_repository,
            self.summary_provider,
            strategy_reader=self.strategy_repository,
            association_repository=failing_repository,
            governance_default_owner="governance-default",
            remediation_window=timedelta(days=2),
        )
        ceu = service.create(
            hypothesis="atomic sync ceu",
            parent_asset_ref="asset-10",
            target_frontstage="retention",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-j"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-10",
            created_by="owner-10",
        )
        card = self.strategy_service.create(
            track="atomic",
            platforms=["xhs"],
            frontstage_roles=["retention"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["market-change"],
            created_by="owner-10",
        )

        with self.assertRaises(RuntimeError):
            failing_repository.associate(
                ceu.ceu_no,
                card.card_no,
                associated_by="owner-10",
                association_reason="should roll back",
            )

        self.assertEqual(failing_repository.list_by_ceu(ceu.ceu_no), [])
        self.assertEqual(
            failing_repository.get_by_ceu_no(ceu.ceu_no).relationship_summary["strategy_card_refs"],
            [],
        )

    def test_invalid_or_retired_associations_enter_governance_queue(self) -> None:
        ceu = self.service.create(
            hypothesis="governance relation ceu",
            parent_asset_ref="asset-8",
            target_frontstage="retention",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-h"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="owner-8",
        )
        retired = self.strategy_service.create(
            track="legacy",
            platforms=["xhs"],
            frontstage_roles=["retention"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["market-change"],
            created_by="owner-8",
        )
        self.strategy_service.transition(
            retired.card_no,
            to_status=StrategyCardStatus.RETIRED,
            reason="retired",
            basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="critic-8",
                summary="retire suggested",
                thirty_day_win_rate=0.03,
                thirty_day_profit_contribution=-10.0,
            ),
            changed_by="owner-8",
        )
        self.relationship_service.associate(
            ceu.ceu_no,
            retired.card_no,
            associated_by="owner-8",
            association_reason="legacy mapping",
        )

        candidates = self.service.list_default_candidates()
        queue = self.relationship_service.list_relationship_governance_queue()
        blocked = self.ceu_repository.get_by_ceu_no(ceu.ceu_no)

        self.assertEqual(candidates, [])
        self.assertEqual(blocked.status, CEUStatus.NEEDS_COMPLETION)
        self.assertEqual(queue[0].ceu.ceu_no, ceu.ceu_no)
        self.assertEqual(queue[0].governance.responsible_party, "governance-default")
        self.assertIn("strategy-card-association-missing", queue[0].governance.missing_items)


    def _create_operating_entry(self, ceu_no: str, payload: dict[str, object]) -> None:
        self.ledger_repository.create_entry(
            LedgerEntryDraft(
                ledger_type="operating",
                occurred_at=datetime(2026, 4, 16, 9, 0, tzinfo=timezone.utc),
                source_type="manual",
                source_id=ceu_no,
                created_by="operator-1",
                payload=payload,
            )
        )

    def _create_risk_entry(self, ceu_no: str, payload: dict[str, object]) -> None:
        self.ledger_repository.create_entry(
            LedgerEntryDraft(
                ledger_type="risk",
                occurred_at=datetime(2026, 4, 16, 10, 0, tzinfo=timezone.utc),
                source_type="manual",
                source_id=ceu_no,
                created_by="operator-1",
                payload=payload,
            )
        )


if __name__ == "__main__":
    unittest.main()