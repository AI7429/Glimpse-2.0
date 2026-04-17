from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.approval.models import RiskLevel
from src.domain.ceu.service import CEUService
from src.domain.experiment.service import ExperimentService
from src.domain.ledger.models import LedgerEntryDraft
from src.domain.strategy.service import StrategyCardService
from src.domain.workbench import (
    WorkbenchConcurrencyConflictError,
    WorkbenchObjectViewService,
    WorkbenchRole,
    WorkbenchService,
    WorkbenchViewKey,
)
from src.infrastructure.persistence.ceu.repository import CEURepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository
from src.infrastructure.persistence.workbench.repository import WorkbenchRepository


class WorkbenchObjectViewServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)

        self.workbench_repository = WorkbenchRepository(self.connection)
        self.workbench_repository.initialize_schema()
        self.ledger_repository = LedgerRepository(self.connection)
        self.ceu_repository = CEURepository(self.connection)
        self.strategy_repository = StrategyCardRepository(self.connection)
        self.experiment_repository = ExperimentRepository(self.connection)

        self.workbench_service = WorkbenchService(self.workbench_repository)
        self.ceu_service = CEUService(self.ceu_repository, association_repository=self.ceu_repository)
        self.strategy_service = StrategyCardService(self.strategy_repository)
        self.experiment_service = ExperimentService(self.experiment_repository)
        self.object_service = WorkbenchObjectViewService(
            workbench_service=self.workbench_service,
            audit_repository=self.workbench_repository,
            ledger_repository=self.ledger_repository,
            ceu_service=self.ceu_service,
            strategy_service=self.strategy_service,
            experiment_service=self.experiment_service,
            association_repository=self.ceu_repository,
        )
        self.workbench_service.assign_role(user_id="operator-1", role=WorkbenchRole.OPERATOR, assigned_by="system")
        self.strategy = self.strategy_service.create(
            track="growth",
            platforms=["douyin"],
            frontstage_roles=["host"],
            content_format="short-video",
            revenue_path="ads",
            known_risks=["copyright"],
            created_by="operator-1",
        )
        self.ceu = self.ceu_service.create(
            hypothesis="ceu integration",
            parent_asset_ref="asset-1",
            target_frontstage="douyin",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-a"}],
            relationship_summary={},
            owner="owner-1",
            created_by="operator-1",
        )
        self.ceu_repository.associate(
            self.ceu.ceu_no,
            self.strategy.card_no,
            associated_by="operator-1",
            association_reason="integration link",
        )
        self.ledger = self.ledger_repository.create_entry(
            LedgerEntryDraft(
                ledger_type="operating",
                occurred_at=_at(1),
                source_type="manual",
                source_id=self.ceu.ceu_no,
                created_by="operator-1",
                payload={"event": "cost", "amount": 120.0, "resource": "budget"},
                source_metadata={"original_source_summary": "campaign setup cost"},
            )
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_list_and_detail_expose_core_object_summaries_and_related_refs(self) -> None:
        experiment = self.object_service.create_object(
            user_id="operator-1",
            view_key=WorkbenchViewKey.EXPERIMENT,
            payload={
                "hypothesis": "integration experiment",
                "ceu_ref": self.ceu.ceu_no,
                "strategy_card_ref": self.strategy.card_no,
                "window_start": _at(1),
                "window_end": _at(2),
                "budget_limit": 150.0,
                "success_criteria": ["ctr up"],
                "failure_criteria": ["ctr down"],
                "risk_level": RiskLevel.LOW.value,
                "approval_required": False,
            },
            reason="create experiment view",
        )

        ceus = self.object_service.list_objects(user_id="operator-1", view_key=WorkbenchViewKey.CEU)
        ledgers = self.object_service.list_objects(user_id="operator-1", view_key=WorkbenchViewKey.MARKET_LEDGER)
        detail = self.object_service.get_object_detail(
            user_id="operator-1",
            view_key=WorkbenchViewKey.EXPERIMENT,
            record_ref=experiment.summary.record_ref,
        )

        self.assertEqual(len(ceus), 1)
        self.assertEqual(ceus[0].related_refs[0].record_ref, self.strategy.card_no)
        self.assertEqual(ledgers[0].related_refs[0].record_ref, self.ceu.ceu_no)
        self.assertEqual(detail.fields["ceu_ref"], self.ceu.ceu_no)
        self.assertEqual(detail.fields["strategy_card_ref"], self.strategy.card_no)
        self.assertEqual(len(detail.audits), 1)
        self.assertEqual(detail.audits[0].reason, "create experiment view")

    def test_update_conflict_is_blocked_and_audited(self) -> None:
        created = self.object_service.create_object(
            user_id="operator-1",
            view_key=WorkbenchViewKey.STRATEGY,
            payload={
                "track": "retention",
                "platforms": ["xhs"],
                "frontstage_roles": ["host"],
                "content_format": "image-post",
                "revenue_path": "ads",
                "known_risks": ["fatigue"],
            },
            reason="create strategy",
        )
        updated = self.object_service.update_object(
            user_id="operator-1",
            view_key=WorkbenchViewKey.STRATEGY,
            record_ref=created.summary.record_ref,
            payload={"track": "retention-updated"},
            expected_updated_at=created.summary.updated_at,
            reason="update strategy",
        )

        with self.assertRaises(WorkbenchConcurrencyConflictError):
            self.object_service.update_object(
                user_id="operator-1",
                view_key=WorkbenchViewKey.STRATEGY,
                record_ref=created.summary.record_ref,
                payload={"track": "stale update"},
                expected_updated_at=created.summary.updated_at,
                reason="stale update",
            )

        audits = self.workbench_repository.list_object_change_audits(
            view_key=WorkbenchViewKey.STRATEGY,
            record_ref=updated.summary.record_ref,
        )

        self.assertEqual([audit.outcome for audit in audits], ["success", "success", "blocked"])
        self.assertEqual(audits[-1].blocking_reason, "workbench-version-conflict")
        self.assertEqual(audits[-1].actual_updated_at, updated.summary.updated_at)


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()