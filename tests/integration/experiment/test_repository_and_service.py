from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.approval import ApprovalAction
from src.domain.approval import ApprovalService
from src.domain.approval.models import RiskLevel
from src.domain.control import GovernanceCapability, ProtectedActionService
from src.domain.experiment import ExperimentResultLinkSource, ExperimentService, ExperimentStatus
from src.infrastructure.persistence.approval.repository import ApprovalRequestRepository
from src.infrastructure.persistence.control.repository import ProtectedActionRepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class ExperimentRepositoryAndServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.approval_repository = ApprovalRequestRepository(self.connection)
        self.protected_action_repository = ProtectedActionRepository(self.connection)
        self.ledger_repository = LedgerRepository(self.connection)
        self.experiment_repository = ExperimentRepository(self.connection)
        self.experiment_repository.initialize_schema()
        self.approval_service = ApprovalService(self.approval_repository)
        self.protected_action_service = ProtectedActionService(
            self.protected_action_repository,
            self.approval_service,
        )
        self.service = ExperimentService(
            self.experiment_repository,
            protected_action_service=self.protected_action_service,
            approval_service=self.approval_service,
            ledger_repository=self.ledger_repository,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_high_risk_experiment_cannot_run_before_governance_approval(self) -> None:
        experiment = self.service.create(
            hypothesis="test aggressive pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=5000.0,
            success_criteria=["revenue increases"],
            failure_criteria=["refunds spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        self.service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submitted", changed_by="operator-1")
        approval_gate = self.approval_service.evaluate_action(
            ApprovalAction(
                action_type="approve-experiment-state-transition",
                action_payload={"target_status": ExperimentStatus.APPROVED.value},
                subject_type="experiment",
                subject_id=experiment.experiment_no,
                requested_by="operator-1",
                requested_at=_at(1),
            ),
            request_type="experiment-state-transition",
        )
        self.approval_service.approve(
            approval_gate.approval_request.approval_no,
            actor="governor-1",
            comment="approved",
            occurred_at=_at(1),
        )
        self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="pre-approved state",
            changed_by="governor-1",
            approval_ref=approval_gate.approval_request.approval_no,
        )
        approved_detail = self.service.get_detail(experiment.experiment_no)

        blocked = self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.RUNNING,
            reason="launch experiment",
            changed_by="operator-1",
            capabilities=(GovernanceCapability.INITIATE.value,),
        )
        detail = self.protected_action_repository.get_action_detail(
            action_type="start-high-risk-experiment",
            subject_type="experiment",
            subject_id=experiment.experiment_no,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(approved_detail.history[-1].approval_ref, approval_gate.approval_request.approval_no)
        self.assertEqual(detail.audits[-1].event_type.value, "review-required")
        self.assertEqual(detail.audits[-1].approval_no, blocked.approval_ref)

    def test_unknown_approval_ref_is_blocked_without_changing_status(self) -> None:
        experiment = self.service.create(
            hypothesis="test aggressive pricing",
            ceu_ref="CEU-9",
            strategy_card_ref="STR-0009",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=5000.0,
            success_criteria=["revenue increases"],
            failure_criteria=["refunds spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        self.service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submitted", changed_by="operator-1")

        blocked = self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="fake approval",
            changed_by="governor-1",
            approval_ref="APR-9999",
        )
        detail = self.service.get_detail(experiment.experiment_no)

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-approval-not-found")
        self.assertEqual(detail.experiment.status, ExperimentStatus.PENDING_APPROVAL)
        self.assertTrue(detail.history[-1].blocked)
        self.assertEqual(detail.history[-1].approval_ref, "APR-9999")
        self.assertEqual(detail.history[-1].blocking_reason, "experiment-approval-not-found")

    def test_high_risk_stop_requires_governance_review(self) -> None:
        experiment = self.service.create(
            hypothesis="stop risky pricing",
            ceu_ref="CEU-3",
            strategy_card_ref="STR-0003",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=1000.0,
            success_criteria=["profit improves"],
            failure_criteria=["refunds spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        approval_gate = self.approval_service.evaluate_action(
            ApprovalAction(
                action_type="approve-experiment-state-transition",
                action_payload={"target_status": ExperimentStatus.APPROVED.value},
                subject_type="experiment",
                subject_id=experiment.experiment_no,
                requested_by="operator-1",
                requested_at=_at(1),
            ),
            request_type="experiment-state-transition",
        )
        self.approval_service.approve(
            approval_gate.approval_request.approval_no,
            actor="governor-1",
            comment="approved",
            occurred_at=_at(1),
        )
        self.service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submitted", changed_by="operator-1")
        self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="approved",
            changed_by="governor-1",
            approval_ref=approval_gate.approval_request.approval_no,
        )
        self.experiment_repository.update(
            experiment.experiment_no,
            status=ExperimentStatus.RUNNING,
            updated_at=_at(1),
            last_transition_at=_at(1),
            last_transition_reason="start",
            last_transition_by="operator-1",
            execution_result=None,
            critic_conclusion=None,
            data_insufficient=False,
            terminal_reason=None,
            terminal_at=None,
            terminal_by=None,
        )

        blocked = self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.STOPPED,
            reason="halt experiment",
            changed_by="operator-1",
            capabilities=(GovernanceCapability.INITIATE.value,),
            execution_result="halted by operator",
        )
        detail = self.protected_action_repository.get_action_detail(
            action_type="stop-high-risk-experiment",
            subject_type="experiment",
            subject_id=experiment.experiment_no,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(detail.audits[-1].event_type.value, "review-required")

    def test_low_risk_experiment_can_complete_with_data_insufficient_and_persist_history(self) -> None:
        experiment = self.service.create(
            hypothesis="thumbnail test",
            ceu_ref="CEU-2",
            strategy_card_ref="STR-0002",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=50.0,
            success_criteria=["ctr increases"],
            failure_criteria=["ctr drops"],
            risk_level=RiskLevel.LOW,
            approval_required=False,
            created_by="operator-1",
        )
        self.service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="ready", changed_by="operator-1")
        self.service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="start", changed_by="operator-1")
        completed = self.service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.COMPLETED,
            reason="window ended without enough data",
            changed_by="operator-1",
            data_insufficient=True,
        )
        detail = self.service.get_detail(experiment.experiment_no)

        self.assertTrue(completed.allowed)
        self.assertTrue(completed.experiment.data_insufficient)
        self.assertEqual(detail.experiment.status, ExperimentStatus.COMPLETED)
        self.assertEqual(len(detail.history), 4)
        self.assertEqual(detail.history[-1].reason, "window ended without enough data")
        self.assertEqual(detail.history[-1].to_status, ExperimentStatus.COMPLETED)

    def test_running_experiment_can_link_result_and_read_summary(self) -> None:
        experiment = _running_low_risk_experiment(self.service)
        entry = self.ledger_repository.create_entry(
            _execution_entry(source_type="manual", source_id="SRC-1")
        )

        linked = self.service.link_result_entry(
            experiment.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-1",
        )
        summary = self.service.get_result_summary(experiment.experiment_no)
        detail = self.service.get_detail(experiment.experiment_no)

        self.assertTrue(linked.allowed)
        self.assertEqual(summary.completion_mode, "manual")
        self.assertEqual(summary.links[0].entry_no, entry.entry_no)
        self.assertIsNotNone(detail.result_summary)
        self.assertEqual(detail.result_summary.links[0].entry_no, entry.entry_no)

    def test_duplicate_result_link_is_blocked_until_shared_attribution_is_configured(self) -> None:
        first = _running_low_risk_experiment(self.service)
        second = _running_low_risk_experiment(self.service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")
        entry = self.ledger_repository.create_entry(
            _execution_entry(source_type="manual", source_id="SRC-2")
        )

        self.service.link_result_entry(
            first.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-1",
        )
        blocked = self.service.link_result_entry(
            second.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-2",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-result-entry-already-linked")

    def test_shared_attribution_approval_creates_second_link_and_persists_allocations(self) -> None:
        first = _running_low_risk_experiment(self.service)
        second = _running_low_risk_experiment(self.service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")
        entry = self.ledger_repository.create_entry(
            _execution_entry(source_type="adapter", source_id="SRC-3")
        )
        self.service.link_result_entry(
            first.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.ADAPTER,
            linked_by="operator-1",
        )

        result = self.service.configure_shared_attribution(
            entry_no=entry.entry_no,
            participant_allocations=[(first.experiment_no, 60.0), (second.experiment_no, 40.0)],
            requested_by="governor-1",
            capabilities=(GovernanceCapability.APPROVE.value,),
            approve=True,
            link_source=ExperimentResultLinkSource.ADAPTER,
        )
        first_summary = self.service.get_result_summary(first.experiment_no)
        second_summary = self.service.get_result_summary(second.experiment_no)

        self.assertTrue(result.allowed)
        self.assertEqual(len(result.links), 2)
        self.assertTrue(all(link.include_in_formal_aggregation for link in result.links))
        self.assertEqual(first_summary.completion_mode, "semi-automatic")
        self.assertEqual(second_summary.completion_mode, "semi-automatic")
        self.assertEqual(len(second_summary.links[0].allocations), 2)
        allocation_map = {
            allocation.subject_id: allocation.allocation_percentage
            for allocation in second_summary.links[0].allocations
        }
        self.assertEqual(allocation_map[first.experiment_no], 60.0)
        self.assertEqual(allocation_map[second.experiment_no], 40.0)

    def test_market_ledger_shared_attribution_is_blocked_by_whitelist(self) -> None:
        first = _running_low_risk_experiment(self.service)
        second = _running_low_risk_experiment(self.service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")
        entry = self.ledger_repository.create_entry(
            _market_entry(source_type="manual", source_id="SRC-4")
        )

        blocked = self.service.configure_shared_attribution(
            entry_no=entry.entry_no,
            participant_allocations=[(first.experiment_no, 50.0), (second.experiment_no, 50.0)],
            requested_by="governor-1",
            capabilities=(GovernanceCapability.APPROVE.value,),
            approve=True,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-shared-attribution-ledger-type-not-allowed")

    def test_auto_result_linking_is_rejected_and_empty_summary_stays_none(self) -> None:
        experiment = _running_low_risk_experiment(self.service)
        entry = self.ledger_repository.create_entry(
            _execution_entry(source_type="adapter", source_id="SRC-5")
        )

        blocked = self.service.link_result_entry(
            experiment.experiment_no,
            entry_no=entry.entry_no,
            link_source=ExperimentResultLinkSource.AUTO,
            linked_by="operator-1",
        )
        summary = self.service.get_result_summary(experiment.experiment_no)

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-auto-result-linking-not-supported")
        self.assertEqual(summary.links, ())
        self.assertEqual(summary.completion_mode, "none")


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


def _running_low_risk_experiment(
    service: ExperimentService,
    *,
    ceu_ref: str = "CEU-1",
    strategy_card_ref: str = "STR-0001",
):
    experiment = service.create(
        hypothesis="thumbnail test",
        ceu_ref=ceu_ref,
        strategy_card_ref=strategy_card_ref,
        window_start=_at(1),
        window_end=_at(2),
        budget_limit=50.0,
        success_criteria=["ctr increases"],
        failure_criteria=["ctr drops"],
        risk_level=RiskLevel.LOW,
        approval_required=False,
        created_by="operator-1",
    )
    service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="ready", changed_by="operator-1")
    running = service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="start", changed_by="operator-1")
    return running.experiment


def _execution_entry(*, source_type: str, source_id: str):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="execution",
        occurred_at=_at(1),
        source_type=source_type,
        source_id=source_id,
        created_by="operator-1",
        payload={"action": "launch", "target": "thumbnail", "result": "improved"},
    )


def _market_entry(*, source_type: str, source_id: str):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="market",
        occurred_at=_at(1),
        source_type=source_type,
        source_id=source_id,
        created_by="operator-1",
        payload={"price_point": 9.9, "instrument": "signal"},
    )


if __name__ == "__main__":
    unittest.main()