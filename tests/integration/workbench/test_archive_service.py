from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.approval.models import RiskLevel
from src.domain.critic import CriticService
from src.domain.experiment import ExperimentResultLinkSource, ExperimentService, ExperimentStatus
from src.domain.ledger.models import LedgerEntryDraft
from src.domain.replay import ReplayService
from src.domain.state_snapshot import StateSnapshotService
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus
from src.domain.strategy.service import StrategyCardService
from src.domain.workbench import StrategyArchiveCategory, WorkbenchArchiveService, WorkbenchRole, WorkbenchService
from src.infrastructure.persistence.critic.repository import CriticRepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.state_snapshot.repository import StateSnapshotRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository
from src.infrastructure.persistence.workbench.repository import WorkbenchRepository


class WorkbenchArchiveServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)

        self.workbench_repository = WorkbenchRepository(self.connection)
        self.workbench_repository.initialize_schema()
        self.strategy_repository = StrategyCardRepository(self.connection)
        self.experiment_repository = ExperimentRepository(self.connection)
        self.ledger_repository = LedgerRepository(self.connection)
        self.snapshot_repository = StateSnapshotRepository(self.connection)
        self.critic_repository = CriticRepository(self.connection)
        self.critic_repository.initialize_schema()

        self.workbench_service = WorkbenchService(self.workbench_repository)
        self.strategy_service = StrategyCardService(self.strategy_repository)
        self.experiment_service = ExperimentService(self.experiment_repository, ledger_repository=self.ledger_repository)
        self.snapshot_service = StateSnapshotService(
            self.snapshot_repository,
            experiment_repository=self.experiment_repository,
            ledger_repository=self.ledger_repository,
        )
        self.critic_service = CriticService(
            self.critic_repository,
            experiment_repository=self.experiment_repository,
            state_snapshot_repository=self.snapshot_repository,
        )
        self.replay_service = ReplayService(
            experiment_gateway=self.experiment_service,
            strategy_gateway=self.strategy_service,
            snapshot_gateway=self.snapshot_service,
            critic_gateway=self.critic_service,
        )
        self.archive_service = WorkbenchArchiveService(
            workbench_service=self.workbench_service,
            strategy_gateway=self.strategy_service,
            replay_gateway=self.replay_service,
            experiment_gateway=self.experiment_service,
        )
        self.workbench_service.assign_role(user_id="observer-1", role=WorkbenchRole.OBSERVER, assigned_by="system")

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_retired_strategy_remains_searchable_with_performance_and_replay(self) -> None:
        active = self.strategy_service.create(
            track="main-track",
            platforms=["douyin"],
            frontstage_roles=["host"],
            content_format="video",
            revenue_path="ads",
            known_risks=["policy"],
            created_by="operator-1",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="retain-main",
                summary="retain main",
                thirty_day_win_rate=0.62,
                thirty_day_profit_contribution=180.0,
            ),
        )
        archived = self.strategy_service.create(
            track="legacy-track",
            platforms=["xhs"],
            frontstage_roles=["editor"],
            content_format="graphic",
            revenue_path="commerce",
            known_risks=["fatigue"],
            created_by="operator-1",
            initial_status=StrategyCardStatus.RETAIN,
            initial_basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="retain-legacy",
                summary="legacy retain",
                thirty_day_win_rate=0.58,
                thirty_day_profit_contribution=90.0,
            ),
        )
        self.strategy_service.update(
            archived.card_no,
            latest_result_evidence=StrategyCardEvidence(
                source_type="critic",
                source_ref="perf-legacy",
                summary="legacy high performance",
                thirty_day_win_rate=0.67,
                thirty_day_profit_contribution=250.0,
            ),
            updated_by="operator-1",
            reason="sync historical performance",
        )
        self.strategy_service.transition(
            archived.card_no,
            to_status=StrategyCardStatus.RETIRED,
            reason="retire legacy strategy",
            basis=StrategyCardEvidence(
                source_type="critic",
                source_ref="retire-legacy",
                summary="retire legacy",
                thirty_day_win_rate=0.61,
                thirty_day_profit_contribution=140.0,
            ),
            changed_by="operator-1",
        )

        experiment = self.experiment_service.create(
            hypothesis="archive replay",
            ceu_ref="CEU-ARCHIVE",
            strategy_card_ref=archived.card_no,
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=80.0,
            success_criteria=["ctr up"],
            failure_criteria=["ctr down"],
            risk_level=RiskLevel.LOW,
            approval_required=False,
            created_by="operator-1",
        )
        self.experiment_service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="ready", changed_by="operator-1")
        running = self.experiment_service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="start", changed_by="operator-1")
        entry = self.ledger_repository.create_entry(
            LedgerEntryDraft(
                ledger_type="execution",
                occurred_at=_at(1),
                source_type="manual",
                source_id=running.experiment.experiment_no,
                created_by="operator-1",
                payload={"action": "launch", "target": "hook", "result": "improved"},
            )
        )
        self.experiment_service.link_result_entry(
            running.experiment.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-1",
        )
        self.snapshot_service.generate_for_experiment(running.experiment.experiment_no, generated_by="operator-1")
        self.critic_service.evaluate_experiment(running.experiment.experiment_no, generated_by="operator-1")

        retired = self.archive_service.list_archive_records(
            user_id="observer-1",
            category=StrategyArchiveCategory.RETIRED,
            query="legacy-track",
        )
        current_main = self.archive_service.list_archive_records(
            user_id="observer-1",
            category=StrategyArchiveCategory.CURRENT_MAIN,
        )
        detail = self.archive_service.get_archive_detail(
            user_id="observer-1",
            record_no=f"retired:{archived.card_no}",
        )

        self.assertEqual([row.card_no for row in retired], [archived.card_no])
        self.assertIn(active.card_no, [row.card_no for row in current_main])
        self.assertNotIn(archived.card_no, [row.card_no for row in current_main])
        self.assertEqual(detail.summary.last_transition_reason, "retire legacy strategy")
        self.assertEqual(detail.latest_result_evidence.source_ref, "perf-legacy")
        self.assertEqual(detail.replay.subject_id, archived.card_no)
        self.assertIn(running.experiment.experiment_no, detail.associated_experiment_refs)


def _at(day: int) -> datetime:
    return datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc) + timedelta(days=day - 1)


if __name__ == "__main__":
    unittest.main()