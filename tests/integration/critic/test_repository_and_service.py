from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.approval.models import RiskLevel
from src.domain.critic import CriticEvidenceStatus, CriticRecommendation, CriticService, CriticSubjectType
from src.domain.experiment import ExperimentResultLinkSource, ExperimentService, ExperimentStatus
from src.domain.state_snapshot import StateSnapshotService
from src.infrastructure.persistence.critic.repository import CriticRepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.state_snapshot.repository import StateSnapshotRepository


class CriticRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.critic_repository = CriticRepository(self.connection)
        self.critic_repository.initialize_schema()
        self.experiment_repository = ExperimentRepository(self.connection)
        self.ledger_repository = LedgerRepository(self.connection)
        self.snapshot_repository = StateSnapshotRepository(self.connection)
        self.experiment_service = ExperimentService(
            self.experiment_repository,
            ledger_repository=self.ledger_repository,
        )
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

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_complete_snapshot_generates_persisted_critic_evaluation(self) -> None:
        experiment = _running_experiment(self.experiment_service)
        for entry_no in (
            self.ledger_repository.create_entry(_execution_entry("SRC-1")).entry_no,
            self.ledger_repository.create_entry(_operating_entry("SRC-2", 220.0, "revenue")).entry_no,
            self.ledger_repository.create_entry(_risk_entry("SRC-3", "low")).entry_no,
        ):
            self.experiment_service.link_result_entry(
                experiment.experiment_no,
                entry_no=entry_no,
                link_source=ExperimentResultLinkSource.ADAPTER,
                linked_by="operator-1",
            )
        snapshot = self.snapshot_service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")

        evaluation = self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")
        reloaded = self.critic_service.get_evaluation(evaluation.evaluation_no)

        self.assertEqual(reloaded.snapshot_ref, snapshot.snapshot_no)
        self.assertEqual(reloaded.evidence_status, CriticEvidenceStatus.SUFFICIENT)
        self.assertEqual(reloaded.recommendation, CriticRecommendation.RETAIN)
        self.assertEqual(reloaded.weight_version_no, "WGT-0001")
        self.assertEqual(len(reloaded.dimension_scores), 5)

    def test_incomplete_snapshot_returns_evidence_insufficient(self) -> None:
        experiment = _running_experiment(self.experiment_service)
        for entry_no in (
            self.ledger_repository.create_entry(_execution_entry("SRC-4")).entry_no,
            self.ledger_repository.create_entry(_operating_entry("SRC-5", 20.0, "revenue")).entry_no,
        ):
            self.experiment_service.link_result_entry(
                experiment.experiment_no,
                entry_no=entry_no,
                link_source=ExperimentResultLinkSource.MANUAL,
                linked_by="operator-1",
            )
        self.snapshot_service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")

        evaluation = self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")

        self.assertEqual(evaluation.evidence_status, CriticEvidenceStatus.EVIDENCE_INSUFFICIENT)
        self.assertIsNone(evaluation.recommendation)
        self.assertFalse(evaluation.allow_formal_recommendation)

    def test_same_window_generates_multiple_evaluation_versions(self) -> None:
        experiment = _running_experiment(self.experiment_service)
        for draft in (
            _execution_entry("SRC-6"),
            _operating_entry("SRC-7", 80.0, "revenue"),
            _risk_entry("SRC-8", "low"),
        ):
            entry = self.ledger_repository.create_entry(draft)
            self.experiment_service.link_result_entry(
                experiment.experiment_no,
                entry_no=entry.entry_no,
                link_source=ExperimentResultLinkSource.ADAPTER,
                linked_by="operator-1",
            )
        self.snapshot_service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")

        first = self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")
        second = self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")
        history = self.critic_service.list_evaluations(
            subject_type=CriticSubjectType.EXPERIMENT,
            subject_id=experiment.experiment_no,
        )

        self.assertNotEqual(first.evaluation_no, second.evaluation_no)
        self.assertEqual([evaluation.evaluation_no for evaluation in history], ["EVA-0001", "EVA-0002"])


def _running_experiment(service: ExperimentService):
    experiment = service.create(
        hypothesis="critic integration test",
        ceu_ref="CEU-1",
        strategy_card_ref="STR-1",
        window_start=_at(1),
        window_end=_at(2),
        budget_limit=100.0,
        success_criteria=["ctr improves"],
        failure_criteria=["ctr drops"],
        risk_level=RiskLevel.LOW,
        approval_required=False,
        created_by="operator-1",
    )
    service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="ready", changed_by="operator-1")
    running = service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="start", changed_by="operator-1")
    return running.experiment


def _execution_entry(source_id: str):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="execution",
        occurred_at=_at(1),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"action": "launch", "target": "thumbnail", "result": "improved"},
    )


def _operating_entry(source_id: str, amount: float, resource: str):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="operating",
        occurred_at=_at(1),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"event": "operating", "amount": amount, "resource": resource},
    )


def _risk_entry(source_id: str, severity: str):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="risk",
        occurred_at=_at(1),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"risk_event": "complaint", "severity": severity},
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()
