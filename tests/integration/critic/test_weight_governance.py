from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.approval import ApprovalService
from src.domain.approval.models import RiskLevel
from src.domain.critic import (
    CriticRecommendation,
    CriticService,
    CriticWeightChangeDraft,
    CriticWeightGovernanceService,
    CriticWeightVersionStatus,
)
from src.domain.experiment import ExperimentResultLinkSource, ExperimentService, ExperimentStatus
from src.domain.state_snapshot import StateSnapshotService
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository
from src.infrastructure.persistence.critic.repository import CriticRepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.state_snapshot.repository import StateSnapshotRepository


class CriticWeightGovernanceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.critic_repository = CriticRepository(self.connection)
        self.critic_repository.initialize_schema()
        self.approval_repository = ApprovalRequestRepository(self.connection)
        self.approval_service = ApprovalService(self.approval_repository)
        self.governance_service = CriticWeightGovernanceService(
            self.critic_repository,
            approval_service=self.approval_service,
            approval_repository=self.approval_repository,
        )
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

    def test_approved_weight_version_becomes_current_only_after_activation(self) -> None:
        proposal = self.governance_service.propose_weight_change(
            CriticWeightChangeDraft(
                effective_month="2026-05",
                weight_payload=_payload(0.15, 0.2, 0.2, 0.25, 0.2),
                change_reason="increase risk sensitivity",
                expected_impact="reduce false promote",
                review_due_at=_at(40),
                affected_subject_refs=("experiment",),
                requested_by="governor-1",
                requested_at=_at(15),
            )
        )

        self.assertEqual(self.critic_repository.get_current_weight_version().version_no, "WGT-0001")

        self.approval_service.approve(
            proposal.approval_request_ref,
            actor="governor-2",
            occurred_at=_at(16),
        )
        activated = self.governance_service.activate_weight_version(proposal.version.version_no)

        self.assertEqual(activated.version_no, "WGT-0002")
        self.assertEqual(activated.status, CriticWeightVersionStatus.ACTIVE)
        self.assertEqual(self.critic_repository.get_weight_version_by_no("WGT-0001").status, CriticWeightVersionStatus.SUPERSEDED)
        self.assertEqual(self.critic_repository.get_current_weight_version().version_no, "WGT-0002")

    def test_rollback_creates_new_version_and_preserves_history(self) -> None:
        proposal = self.governance_service.propose_weight_change(
            CriticWeightChangeDraft(
                effective_month="2026-05",
                weight_payload=_payload(0.15, 0.2, 0.2, 0.25, 0.2),
                change_reason="increase risk sensitivity",
                expected_impact="reduce false promote",
                review_due_at=_at(40),
                requested_by="governor-1",
                requested_at=_at(15),
            )
        )
        self.approval_service.approve(proposal.approval_request_ref, actor="governor-2", occurred_at=_at(16))
        self.governance_service.activate_weight_version(proposal.version.version_no)

        rollback = self.governance_service.propose_rollback(
            rollback_reason="unexpected retention bias",
            expected_impact="restore original baseline",
            review_due_at=_at(45),
            requested_by="governor-3",
            requested_at=_at(17),
        )
        self.approval_service.approve(rollback.approval_request_ref, actor="governor-4", occurred_at=_at(18))
        activated = self.governance_service.activate_weight_version(rollback.version.version_no)

        self.assertEqual(activated.version_no, "WGT-0003")
        self.assertEqual(activated.rolled_back_from_ref, "WGT-0002")
        self.assertEqual(activated.weight_payload, self.critic_repository.get_weight_version_by_no("WGT-0001").weight_payload)
        self.assertEqual(self.critic_repository.get_weight_version_by_no("WGT-0002").status, CriticWeightVersionStatus.SUPERSEDED)

    def test_existing_evaluation_keeps_original_weight_version_after_governance_change(self) -> None:
        experiment = _running_experiment(self.experiment_service)
        for entry_no in (
            self.ledger_repository.create_entry(_execution_entry("SRC-1")).entry_no,
            self.ledger_repository.create_entry(_operating_entry("SRC-2", 240.0, "revenue")).entry_no,
            self.ledger_repository.create_entry(_risk_entry("SRC-3", "low")).entry_no,
        ):
            self.experiment_service.link_result_entry(
                experiment.experiment_no,
                entry_no=entry_no,
                link_source=ExperimentResultLinkSource.ADAPTER,
                linked_by="operator-1",
            )
        self.snapshot_service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")
        baseline = self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")

        proposal = self.governance_service.propose_weight_change(
            CriticWeightChangeDraft(
                effective_month="2026-05",
                weight_payload=_payload(0.1, 0.2, 0.2, 0.3, 0.2),
                change_reason="risk-first month",
                expected_impact="more conservative recommendation mix",
                review_due_at=_at(40),
                requested_by="governor-1",
                requested_at=_at(15),
            )
        )
        self.approval_service.approve(proposal.approval_request_ref, actor="governor-2", occurred_at=_at(16))
        self.governance_service.activate_weight_version(proposal.version.version_no)

        reloaded = self.critic_service.get_evaluation(baseline.evaluation_no)

        self.assertEqual(reloaded.weight_version_no, "WGT-0001")
        self.assertEqual(reloaded.recommendation, CriticRecommendation.RETAIN)
        self.assertEqual(self.critic_repository.get_current_weight_version().version_no, "WGT-0002")


def _running_experiment(service: ExperimentService):
    experiment = service.create(
        hypothesis="critic governance integration test",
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


def _payload(revenue: float, asset: float, transferability: float, risk: float, human: float) -> dict[str, float]:
    return {
        "revenue_contribution": revenue,
        "asset_compounding": asset,
        "transferability": transferability,
        "risk_loss": risk,
        "human_effort": human,
    }


def _at(day: int) -> datetime:
    return datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc) + timedelta(days=day - 1)


if __name__ == "__main__":
    unittest.main()