from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.approval.models import ApprovalRequest, ApprovalRequestDetail, ApprovalStatus
from src.domain.approval.models import RiskLevel
from src.domain.control.models import ProtectedActionCheckResult
from src.domain.experiment import (
    ExperimentRecord,
    ExperimentResultLink,
    ExperimentResultLinkSource,
    ExperimentService,
    ExperimentStatus,
    ExperimentTransitionEntry,
)
from src.domain.experiment.models import SharedAttributionAllocation, SharedAttributionStatus
from src.domain.ledger.models import LedgerEntry


class InMemoryExperimentRepository:
    def __init__(self) -> None:
        self.experiments: list[ExperimentRecord] = []
        self.history: dict[str, list[ExperimentTransitionEntry]] = {}
        self.result_links: list[ExperimentResultLink] = []

    def create(self, draft):
        now = _at(1)
        record = ExperimentRecord(
            id=f"exp-id-{len(self.experiments) + 1}",
            experiment_no=f"EXP-{len(self.experiments) + 1:04d}",
            hypothesis=draft.hypothesis,
            ceu_ref=draft.ceu_ref,
            strategy_card_ref=draft.strategy_card_ref,
            window_start=draft.window_start,
            window_end=draft.window_end,
            budget_limit=draft.budget_limit,
            success_criteria=draft.success_criteria,
            failure_criteria=draft.failure_criteria,
            risk_level=draft.risk_level,
            approval_required=draft.approval_required,
            execution_result=draft.execution_result,
            critic_conclusion=draft.critic_conclusion,
            data_insufficient=draft.data_insufficient,
            status=draft.status,
            created_by=draft.created_by,
            created_at=now,
            updated_at=now,
            last_transition_at=now,
            last_transition_reason=draft.last_transition_reason,
            last_transition_by=draft.last_transition_by,
            terminal_reason=draft.terminal_reason,
            terminal_at=draft.terminal_at,
            terminal_by=draft.terminal_by,
        )
        self.experiments.append(record)
        self.history[record.experiment_no] = [
            ExperimentTransitionEntry(
                from_status=ExperimentStatus.DRAFT,
                to_status=ExperimentStatus.DRAFT,
                reason="created",
                changed_by=draft.created_by,
                changed_at=now,
                blocked=False,
                metadata={"created": True},
            )
        ]
        return record

    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        for experiment in self.experiments:
            if experiment.experiment_no == experiment_no:
                return experiment
        raise LookupError(experiment_no)

    def update(self, experiment_no: str, **changes):
        for index, experiment in enumerate(self.experiments):
            if experiment.experiment_no != experiment_no:
                continue
            updated = replace(experiment, **changes)
            self.experiments[index] = updated
            return updated
        raise LookupError(experiment_no)

    def append_history(self, experiment_no: str, entry: ExperimentTransitionEntry):
        self.history.setdefault(experiment_no, []).append(entry)
        return entry

    def transition_with_history(self, experiment_no: str, **changes):
        entry = changes["entry"]
        self.history.setdefault(experiment_no, []).append(entry)
        updated = self.update(
            experiment_no,
            status=changes["status"],
            updated_at=changes["updated_at"],
            last_transition_at=changes["last_transition_at"],
            last_transition_reason=changes["last_transition_reason"],
            last_transition_by=changes["last_transition_by"],
            execution_result=changes["execution_result"],
            critic_conclusion=changes["critic_conclusion"],
            data_insufficient=changes["data_insufficient"],
            terminal_reason=changes["terminal_reason"],
            terminal_at=changes["terminal_at"],
            terminal_by=changes["terminal_by"],
        )
        return updated, entry

    def list_history(self, experiment_no: str):
        return list(self.history.get(experiment_no, []))

    def create_result_link(
        self,
        *,
        experiment_no: str,
        entry_no: str,
        ledger_type: str,
        entry_source_type: str,
        entry_source_id: str,
        link_source: ExperimentResultLinkSource,
        linked_by: str,
        linked_at: datetime,
        shared_group_ref: str | None = None,
        shared_attribution_status: SharedAttributionStatus = SharedAttributionStatus.NONE,
        include_in_formal_aggregation: bool = True,
    ):
        link = ExperimentResultLink(
            experiment_no=experiment_no,
            entry_no=entry_no,
            ledger_type=ledger_type,
            entry_source_type=entry_source_type,
            entry_source_id=entry_source_id,
            link_source=link_source,
            linked_by=linked_by,
            linked_at=linked_at,
            shared_group_ref=shared_group_ref,
            shared_attribution_status=shared_attribution_status,
            include_in_formal_aggregation=include_in_formal_aggregation,
        )
        self.result_links.append(link)
        return link

    def list_result_links(self, experiment_no: str):
        return [link for link in self.result_links if link.experiment_no == experiment_no]

    def list_result_links_for_entry(self, entry_no: str):
        return [link for link in self.result_links if link.entry_no == entry_no]

    def apply_shared_attribution(
        self,
        *,
        entry_no: str,
        share_group_ref: str,
        status: SharedAttributionStatus,
        include_in_formal_aggregation: bool,
        links_to_create: list[ExperimentResultLink],
        allocations: list[SharedAttributionAllocation],
        updated_by: str,
        updated_at: datetime,
    ):
        for link in links_to_create:
            self.result_links.append(
                ExperimentResultLink(
                    experiment_no=link.experiment_no,
                    entry_no=link.entry_no,
                    ledger_type=link.ledger_type,
                    entry_source_type=link.entry_source_type,
                    entry_source_id=link.entry_source_id,
                    link_source=link.link_source,
                    linked_by=link.linked_by,
                    linked_at=link.linked_at,
                    shared_group_ref=share_group_ref,
                    shared_attribution_status=status,
                    include_in_formal_aggregation=include_in_formal_aggregation,
                    allocations=tuple(allocations),
                )
            )
        updated_links: list[ExperimentResultLink] = []
        remaining_links: list[ExperimentResultLink] = []
        for link in self.result_links:
            if link.entry_no != entry_no:
                remaining_links.append(link)
                continue
            updated_links.append(
                ExperimentResultLink(
                    experiment_no=link.experiment_no,
                    entry_no=link.entry_no,
                    ledger_type=link.ledger_type,
                    entry_source_type=link.entry_source_type,
                    entry_source_id=link.entry_source_id,
                    link_source=link.link_source,
                    linked_by=link.linked_by,
                    linked_at=link.linked_at,
                    shared_group_ref=share_group_ref,
                    shared_attribution_status=status,
                    include_in_formal_aggregation=include_in_formal_aggregation,
                    allocations=tuple(allocations),
                )
            )
        self.result_links = remaining_links + updated_links
        return self.list_result_links_for_entry(entry_no)


class FakeLedgerRepository:
    def __init__(self, entries: dict[str, LedgerEntry] | None = None) -> None:
        self.entries = entries or {}

    def get_by_entry_no(self, entry_no: str) -> LedgerEntry:
        return self.entries[entry_no]


class FakeProtectedActionService:
    def __init__(self, result: ProtectedActionCheckResult | None = None) -> None:
        self.result = result or ProtectedActionCheckResult(allowed=True, blocking_reason=None)
        self.calls = []

    def evaluate_action(self, action, *, capabilities=()):
        self.calls.append((action, capabilities))
        return self.result


class FakeApprovalService:
    def __init__(self, details: dict[str, ApprovalRequestDetail] | None = None) -> None:
        self.details = details or {}

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        return self.details[approval_no]


class ExperimentServiceUnitTests(unittest.TestCase):
    def test_running_experiment_can_link_result_and_expose_manual_summary(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {
                "LED-000001": _ledger_entry(
                    entry_no="LED-000001",
                    ledger_type="execution",
                    source_type="manual",
                )
            }
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        experiment = _running_low_risk_experiment(service)

        linked = service.link_result_entry(
            experiment.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-1",
        )
        summary = service.get_result_summary(experiment.experiment_no)

        self.assertTrue(linked.allowed)
        self.assertEqual(linked.link.entry_no, "LED-000001")
        self.assertEqual(summary.completion_mode, "manual")
        self.assertEqual(summary.links[0].link_source, ExperimentResultLinkSource.MANUAL)

    def test_duplicate_result_link_is_blocked_by_default(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {"LED-000001": _ledger_entry(entry_no="LED-000001", ledger_type="execution", source_type="manual")}
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        first = _running_low_risk_experiment(service)
        second = _running_low_risk_experiment(service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")

        service.link_result_entry(
            first.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-1",
        )
        blocked = service.link_result_entry(
            second.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.MANUAL,
            linked_by="operator-2",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-result-entry-already-linked")

    def test_shared_attribution_requires_governance_and_exact_total(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {"LED-000001": _ledger_entry(entry_no="LED-000001", ledger_type="execution", source_type="adapter")}
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        first = _running_low_risk_experiment(service)
        second = _running_low_risk_experiment(service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")
        service.link_result_entry(
            first.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.ADAPTER,
            linked_by="operator-1",
        )

        blocked = service.configure_shared_attribution(
            entry_no="LED-000001",
            participant_allocations=[(first.experiment_no, 60.0), (second.experiment_no, 40.0)],
            requested_by="operator-1",
            capabilities=(),
            approve=True,
            link_source=ExperimentResultLinkSource.ADAPTER,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-shared-attribution-governance-approve-required")
        with self.assertRaisesRegex(ValueError, "must total 100"):
            service.configure_shared_attribution(
                entry_no="LED-000001",
                participant_allocations=[(first.experiment_no, 70.0), (second.experiment_no, 20.0)],
                requested_by="governor-1",
                capabilities=("governance_approve",),
                approve=True,
                link_source=ExperimentResultLinkSource.ADAPTER,
            )

    def test_shared_attribution_approval_creates_second_link_and_preserves_adapter_summary(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {"LED-000001": _ledger_entry(entry_no="LED-000001", ledger_type="execution", source_type="adapter")}
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        first = _running_low_risk_experiment(service)
        second = _running_low_risk_experiment(service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")
        service.link_result_entry(
            first.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.ADAPTER,
            linked_by="operator-1",
        )

        result = service.configure_shared_attribution(
            entry_no="LED-000001",
            participant_allocations=[(first.experiment_no, 60.0), (second.experiment_no, 40.0)],
            requested_by="governor-1",
            capabilities=("governance_approve",),
            approve=True,
            link_source=ExperimentResultLinkSource.ADAPTER,
        )
        summary = service.get_result_summary(second.experiment_no)

        self.assertTrue(result.allowed)
        self.assertEqual(len(result.links), 2)
        self.assertTrue(all(link.include_in_formal_aggregation for link in result.links))
        self.assertTrue(all(link.shared_attribution_status == SharedAttributionStatus.APPROVED for link in result.links))
        self.assertEqual(summary.completion_mode, "semi-automatic")
        self.assertEqual(summary.links[0].allocations[0].subject_type, "experiment")

    def test_market_ledger_cannot_enter_shared_attribution_whitelist(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {"LED-000001": _ledger_entry(entry_no="LED-000001", ledger_type="market", source_type="manual")}
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        first = _running_low_risk_experiment(service)
        second = _running_low_risk_experiment(service, ceu_ref="CEU-2", strategy_card_ref="STR-0002")

        blocked = service.configure_shared_attribution(
            entry_no="LED-000001",
            participant_allocations=[(first.experiment_no, 50.0), (second.experiment_no, 50.0)],
            requested_by="governor-1",
            capabilities=("governance_approve",),
            approve=True,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-shared-attribution-ledger-type-not-allowed")

    def test_empty_result_summary_does_not_claim_manual_completion(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = _running_low_risk_experiment(service)

        summary = service.get_result_summary(experiment.experiment_no)

        self.assertEqual(summary.links, ())
        self.assertEqual(summary.completion_mode, "none")

    def test_auto_result_linking_is_blocked_in_story_4_2(self) -> None:
        repository = InMemoryExperimentRepository()
        ledger_repository = FakeLedgerRepository(
            {"LED-000001": _ledger_entry(entry_no="LED-000001", ledger_type="execution", source_type="adapter")}
        )
        service = ExperimentService(repository, ledger_repository=ledger_repository)
        experiment = _running_low_risk_experiment(service)

        linked = service.link_result_entry(
            experiment.experiment_no,
            entry_no="LED-000001",
            link_source=ExperimentResultLinkSource.AUTO,
            linked_by="operator-1",
        )
        shared = service.configure_shared_attribution(
            entry_no="LED-000001",
            participant_allocations=[(experiment.experiment_no, 50.0), ("EXP-9999", 50.0)],
            requested_by="governor-1",
            capabilities=("governance_approve",),
            approve=True,
            link_source=ExperimentResultLinkSource.AUTO,
        )

        self.assertFalse(linked.allowed)
        self.assertEqual(linked.blocking_reason, "experiment-auto-result-linking-not-supported")
        self.assertFalse(shared.allowed)
        self.assertEqual(shared.blocking_reason, "experiment-auto-result-linking-not-supported")

    def test_missing_success_or_failure_criteria_blocks_running(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = service.create(
            hypothesis="test short titles",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=200.0,
            success_criteria=[],
            failure_criteria=["ctr below baseline"],
            risk_level=RiskLevel.LOW,
            approval_required=False,
            created_by="operator-1",
        )
        approved = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="low risk ready",
            changed_by="operator-1",
        )
        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.RUNNING,
            reason="start run",
            changed_by="operator-1",
        )

        self.assertTrue(approved.allowed)
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-missing-required-fields:success_criteria")
        self.assertTrue(blocked.history_entry.blocked)

    def test_medium_risk_cannot_skip_pending_approval(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = service.create(
            hypothesis="test paid traffic",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=1000.0,
            success_criteria=["cpa below threshold"],
            failure_criteria=["burn exceeds limit"],
            risk_level=RiskLevel.MEDIUM,
            approval_required=True,
            created_by="operator-1",
        )
        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="skip approval",
            changed_by="operator-1",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-pending-approval-required")

    def test_completed_requires_outcome_or_data_insufficient(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = _low_risk_experiment(service)
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="approved", changed_by="operator-1")
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="started", changed_by="operator-1")

        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.COMPLETED,
            reason="done",
            changed_by="operator-1",
        )
        allowed = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.COMPLETED,
            reason="done with data gap",
            changed_by="operator-1",
            data_insufficient=True,
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-terminal-outcome-required")
        self.assertTrue(allowed.allowed)
        self.assertTrue(allowed.experiment.data_insufficient)

    def test_terminal_status_is_recorded_and_running_cannot_resume(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = _low_risk_experiment(service)
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="approved", changed_by="operator-1")
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="started", changed_by="operator-1")
        completed = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.COMPLETED,
            reason="met target",
            changed_by="operator-1",
            execution_result="ctr improved",
        )
        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.RUNNING,
            reason="resume",
            changed_by="operator-1",
        )

        self.assertTrue(completed.allowed)
        self.assertEqual(completed.experiment.terminal_reason, "met target")
        self.assertEqual(completed.experiment.terminal_by, "operator-1")
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "invalid-experiment-status-transition")

    def test_high_risk_running_requires_governance_boundary(self) -> None:
        repository = InMemoryExperimentRepository()
        approval_service = FakeApprovalService(
            {
                "APR-1001": ApprovalRequestDetail(
                    request=ApprovalRequest(
                        id="approval-id-2",
                        approval_no="APR-1001",
                        request_type="experiment-state-transition",
                        risk_level=RiskLevel.HIGH,
                        subject_type="experiment",
                        subject_id="EXP-0001",
                        action_type="approve-experiment-state-transition",
                        action_payload={"target_status": ExperimentStatus.APPROVED.value},
                        action_requested_by="operator-1",
                        action_requested_at=_at(1),
                        required_approvals=1,
                        status=ApprovalStatus.APPROVED,
                        created_by="operator-1",
                        created_at=_at(1),
                        updated_at=_at(1),
                    ),
                    decisions=(),
                )
            }
        )
        protected_action_service = FakeProtectedActionService(
            ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-approval-required",
                audit_ref="PAA-0001",
                approval_ref="APR-0001",
            )
        )
        service = ExperimentService(
            repository,
            protected_action_service=protected_action_service,
            approval_service=approval_service,
        )
        experiment = service.create(
            hypothesis="launch risky pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=3000.0,
            success_criteria=["revenue improves"],
            failure_criteria=["complaints spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submit", changed_by="operator-1")
        service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="approved",
            changed_by="approver-1",
            approval_ref="APR-1001",
        )

        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.RUNNING,
            reason="start high risk experiment",
            changed_by="operator-1",
            capabilities=("governance_initiate",),
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(blocked.approval_ref, "APR-0001")
        self.assertEqual(protected_action_service.calls[-1][0].action_type, "start-high-risk-experiment")

    def test_pending_approval_requires_real_approved_approval_ref(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = service.create(
            hypothesis="launch risky pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=3000.0,
            success_criteria=["revenue improves"],
            failure_criteria=["complaints spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submit", changed_by="operator-1")

        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="approved",
            changed_by="approver-1",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-approval-ref-required")

    def test_pending_approval_rejects_unknown_approval_ref_with_blocked_history(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository, approval_service=FakeApprovalService({}))
        experiment = service.create(
            hypothesis="launch risky pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=3000.0,
            success_criteria=["revenue improves"],
            failure_criteria=["complaints spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submit", changed_by="operator-1")

        blocked = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="approved",
            changed_by="approver-1",
            approval_ref="APR-MISSING",
        )

        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.blocking_reason, "experiment-approval-not-found")
        self.assertTrue(blocked.history_entry.blocked)
        self.assertEqual(blocked.history_entry.approval_ref, "APR-MISSING")

    def test_pending_approval_validates_approval_request_before_approved(self) -> None:
        repository = InMemoryExperimentRepository()
        approval_service = FakeApprovalService(
            {
                "APR-2001": ApprovalRequestDetail(
                    request=ApprovalRequest(
                        id="approval-id-1",
                        approval_no="APR-2001",
                        request_type="experiment-state-transition",
                        risk_level=RiskLevel.HIGH,
                        subject_type="experiment",
                        subject_id="EXP-0001",
                        action_type="approve-experiment-state-transition",
                        action_payload={"target_status": ExperimentStatus.APPROVED.value},
                        action_requested_by="operator-1",
                        action_requested_at=_at(1),
                        required_approvals=1,
                        status=ApprovalStatus.APPROVED,
                        created_by="operator-1",
                        created_at=_at(1),
                        updated_at=_at(1),
                    ),
                    decisions=(),
                )
            }
        )
        service = ExperimentService(repository, approval_service=approval_service)
        experiment = service.create(
            hypothesis="launch risky pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=3000.0,
            success_criteria=["revenue improves"],
            failure_criteria=["complaints spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.PENDING_APPROVAL, reason="submit", changed_by="operator-1")

        approved = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.APPROVED,
            reason="approved",
            changed_by="approver-1",
            approval_ref="APR-2001",
        )

        self.assertTrue(approved.allowed)
        self.assertEqual(approved.experiment.status, ExperimentStatus.APPROVED)
        self.assertEqual(approved.approval_ref, "APR-2001")
        self.assertEqual(approved.history_entry.approval_ref, "APR-2001")

    def test_high_risk_stop_and_rollback_require_governance_boundary(self) -> None:
        repository = InMemoryExperimentRepository()
        protected_action_service = FakeProtectedActionService(
            ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="protected-action-governance-approval-required",
                audit_ref="PAA-0002",
                approval_ref="APR-0002",
            )
        )
        service = ExperimentService(repository, protected_action_service=protected_action_service)
        experiment = service.create(
            hypothesis="launch risky pricing",
            ceu_ref="CEU-1",
            strategy_card_ref="STR-0001",
            window_start=_at(1),
            window_end=_at(2),
            budget_limit=3000.0,
            success_criteria=["revenue improves"],
            failure_criteria=["complaints spike"],
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            created_by="operator-1",
        )
        repository.update(experiment.experiment_no, status=ExperimentStatus.RUNNING)

        stopped = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.STOPPED,
            reason="operator stop",
            changed_by="operator-1",
            capabilities=("governance_initiate",),
            execution_result="manual stop",
        )
        rolled_back = service.transition(
            experiment.experiment_no,
            to_status=ExperimentStatus.ROLLEDBACK,
            reason="rollback run",
            changed_by="operator-1",
            capabilities=("governance_initiate",),
        )

        self.assertFalse(stopped.allowed)
        self.assertEqual(stopped.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(protected_action_service.calls[0][0].action_type, "stop-high-risk-experiment")
        self.assertFalse(rolled_back.allowed)
        self.assertEqual(rolled_back.blocking_reason, "protected-action-governance-approval-required")
        self.assertEqual(protected_action_service.calls[1][0].action_type, "rollback-high-risk-experiment")

    def test_transition_history_is_queryable_for_allowed_and_blocked_changes(self) -> None:
        repository = InMemoryExperimentRepository()
        service = ExperimentService(repository)
        experiment = _low_risk_experiment(service)
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="approved", changed_by="operator-1")
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="started", changed_by="operator-1")
        service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="duplicate", changed_by="operator-1")
        detail = service.get_detail(experiment.experiment_no)

        self.assertEqual(detail.history[0].reason, "created")
        self.assertEqual(detail.history[1].to_status, ExperimentStatus.APPROVED)
        self.assertEqual(detail.history[2].to_status, ExperimentStatus.RUNNING)
        self.assertTrue(detail.history[3].blocked)
        self.assertEqual(detail.history[3].blocking_reason, "experiment-status-unchanged")


def _low_risk_experiment(service: ExperimentService) -> ExperimentRecord:
    return service.create(
        hypothesis="test thumbnail variant",
        ceu_ref="CEU-1",
        strategy_card_ref="STR-0001",
        window_start=_at(1),
        window_end=_at(2),
        budget_limit=100.0,
        success_criteria=["ctr improves"],
        failure_criteria=["ctr worsens"],
        risk_level=RiskLevel.LOW,
        approval_required=False,
        created_by="operator-1",
    )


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


def _ledger_entry(*, entry_no: str, ledger_type: str, source_type: str) -> LedgerEntry:
    return LedgerEntry(
        id=f"id-{entry_no}",
        entry_no=entry_no,
        ledger_type=ledger_type,
        occurred_at=_at(1),
        source_type=source_type,
        source_id=f"SRC-{entry_no}",
        created_by="operator-1",
        payload=_payload_for(ledger_type),
        source_metadata={},
        duplicate_status="normal",
        include_in_aggregation=True,
        duplicate_group_id=None,
        duplicate_note=None,
        duplicate_signature=None,
        idempotency_key=None,
        created_at=_at(1),
    )


def _payload_for(ledger_type: str) -> dict[str, object]:
    if ledger_type == "execution":
        return {"action": "launch", "target": "thumbnail", "result": "improved"}
    if ledger_type == "operating":
        return {"event": "profit", "amount": 120.0, "resource": "budget"}
    if ledger_type == "risk":
        return {"risk_event": "complaint", "severity": "medium"}
    return {"price_point": 9.9, "instrument": "market-signal"}


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()