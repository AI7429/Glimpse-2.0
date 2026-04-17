from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4
from typing import Any, Protocol

from src.domain.approval.models import ApprovalStatus
from src.domain.approval.models import RiskLevel
from src.domain.control import GovernanceCapability, ProtectedActionCheckResult, ProtectedActionRequest
from src.domain.experiment.models import (
    ExperimentDetail,
    ExperimentDraft,
    ExperimentRecord,
    ExperimentResultLink,
    ExperimentResultLinkResult,
    ExperimentResultLinkSource,
    ExperimentResultSummary,
    ExperimentStatus,
    SharedAttributionAllocation,
    SharedAttributionStatus,
    ExperimentTransitionEntry,
    ExperimentTransitionResult,
)


class ExperimentRepository(Protocol):
    def create(self, draft: ExperimentDraft) -> ExperimentRecord:
        ...

    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        ...

    def update(self, experiment_no: str, **changes: Any) -> ExperimentRecord:
        ...

    def append_history(self, experiment_no: str, entry: ExperimentTransitionEntry) -> ExperimentTransitionEntry:
        ...

    def transition_with_history(
        self,
        experiment_no: str,
        *,
        entry: ExperimentTransitionEntry,
        status: ExperimentStatus,
        updated_at: datetime,
        last_transition_at: datetime,
        last_transition_reason: str,
        last_transition_by: str,
        execution_result: str | None,
        critic_conclusion: str | None,
        data_insufficient: bool,
        terminal_reason: str | None,
        terminal_at: datetime | None,
        terminal_by: str | None,
    ) -> tuple[ExperimentRecord, ExperimentTransitionEntry]:
        ...

    def list_history(self, experiment_no: str) -> list[ExperimentTransitionEntry]:
        ...

    def list_by_strategy_card_ref(self, strategy_card_ref: str) -> list[ExperimentRecord]:
        ...

    def list_by_window(
        self,
        *,
        window_start: datetime,
        window_end: datetime,
    ) -> list[ExperimentRecord]:
        ...

    def list_all(self) -> list[ExperimentRecord]:
        ...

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
    ) -> ExperimentResultLink:
        ...

    def list_result_links(self, experiment_no: str) -> list[ExperimentResultLink]:
        ...

    def list_result_links_for_entry(self, entry_no: str) -> list[ExperimentResultLink]:
        ...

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
    ) -> list[ExperimentResultLink]:
        ...


class LedgerRepositoryPort(Protocol):
    def get_by_entry_no(self, entry_no: str):
        ...


class ProtectedActionServicePort(Protocol):
    def evaluate_action(
        self,
        action: ProtectedActionRequest,
        *,
        capabilities=(),
    ) -> ProtectedActionCheckResult:
        ...


class ApprovalServicePort(Protocol):
    def get_request_detail(self, approval_no: str):
        ...


class ExperimentService:
    _TERMINAL_STATUSES = {
        ExperimentStatus.COMPLETED,
        ExperimentStatus.STOPPED,
        ExperimentStatus.ROLLEDBACK,
    }
    _ALLOWED_TRANSITIONS = {
        ExperimentStatus.DRAFT: {ExperimentStatus.PENDING_APPROVAL, ExperimentStatus.APPROVED},
        ExperimentStatus.PENDING_APPROVAL: {
            ExperimentStatus.APPROVED,
            ExperimentStatus.STOPPED,
            ExperimentStatus.DRAFT,
        },
        ExperimentStatus.APPROVED: {ExperimentStatus.RUNNING, ExperimentStatus.STOPPED},
        ExperimentStatus.RUNNING: {
            ExperimentStatus.COMPLETED,
            ExperimentStatus.STOPPED,
            ExperimentStatus.ROLLEDBACK,
        },
        ExperimentStatus.COMPLETED: set(),
        ExperimentStatus.STOPPED: set(),
        ExperimentStatus.ROLLEDBACK: set(),
    }
    _LINKABLE_STATUSES = {ExperimentStatus.RUNNING}
    _SHARED_LEDGER_TYPE_WHITELIST = frozenset({"execution", "operating", "risk"})

    def __init__(
        self,
        repository: ExperimentRepository,
        *,
        protected_action_service: ProtectedActionServicePort | None = None,
        approval_service: ApprovalServicePort | None = None,
        ledger_repository: LedgerRepositoryPort | None = None,
    ) -> None:
        self.repository = repository
        self.protected_action_service = protected_action_service
        self.approval_service = approval_service
        self.ledger_repository = ledger_repository

    def create(
        self,
        *,
        hypothesis: str,
        ceu_ref: str,
        strategy_card_ref: str,
        window_start: datetime,
        window_end: datetime,
        budget_limit: float,
        success_criteria: list[str],
        failure_criteria: list[str],
        risk_level: RiskLevel | str,
        approval_required: bool,
        created_by: str,
        execution_result: str | None = None,
        critic_conclusion: str | None = None,
        data_insufficient: bool = False,
    ) -> ExperimentRecord:
        normalized_risk = _risk_level(risk_level)
        draft = ExperimentDraft(
            hypothesis=_required_text(hypothesis, "hypothesis"),
            ceu_ref=_required_text(ceu_ref, "ceu_ref"),
            strategy_card_ref=_required_text(strategy_card_ref, "strategy_card_ref"),
            window_start=_required_datetime(window_start, "window_start"),
            window_end=_required_datetime(window_end, "window_end"),
            budget_limit=_required_non_negative_number(budget_limit, "budget_limit"),
            success_criteria=_normalize_text_list(success_criteria, "success_criteria"),
            failure_criteria=_normalize_text_list(failure_criteria, "failure_criteria"),
            risk_level=normalized_risk,
            approval_required=bool(approval_required),
            execution_result=_optional_text(execution_result),
            critic_conclusion=_optional_text(critic_conclusion),
            data_insufficient=bool(data_insufficient),
            created_by=_required_text(created_by, "created_by"),
            last_transition_by=_required_text(created_by, "created_by"),
        )
        if draft.window_end < draft.window_start:
            raise ValueError("window_end must be after window_start")
        return self.repository.create(draft)

    def update(
        self,
        experiment_no: str,
        *,
        hypothesis: str | None = None,
        ceu_ref: str | None = None,
        strategy_card_ref: str | None = None,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
        budget_limit: float | None = None,
        success_criteria: list[str] | None = None,
        failure_criteria: list[str] | None = None,
        approval_required: bool | None = None,
        execution_result: str | None = None,
        critic_conclusion: str | None = None,
        data_insufficient: bool | None = None,
        updated_by: str = "system",
        reason: str = "updated",
    ) -> ExperimentRecord:
        _required_text(updated_by, "updated_by")
        _required_text(reason, "reason")
        current = self.repository.get_by_experiment_no(experiment_no)
        changes: dict[str, Any] = {
            "updated_at": _utc_now(),
            "last_transition_reason": current.last_transition_reason,
            "last_transition_by": current.last_transition_by,
            "last_transition_at": current.last_transition_at,
        }
        if hypothesis is not None:
            changes["hypothesis"] = _required_text(hypothesis, "hypothesis")
        if ceu_ref is not None:
            changes["ceu_ref"] = _required_text(ceu_ref, "ceu_ref")
        if strategy_card_ref is not None:
            changes["strategy_card_ref"] = _required_text(strategy_card_ref, "strategy_card_ref")
        if window_start is not None:
            changes["window_start"] = _required_datetime(window_start, "window_start")
        if window_end is not None:
            changes["window_end"] = _required_datetime(window_end, "window_end")
        if budget_limit is not None:
            changes["budget_limit"] = _required_non_negative_number(budget_limit, "budget_limit")
        if success_criteria is not None:
            changes["success_criteria"] = _normalize_text_list(success_criteria, "success_criteria")
        if failure_criteria is not None:
            changes["failure_criteria"] = _normalize_text_list(failure_criteria, "failure_criteria")
        if approval_required is not None:
            changes["approval_required"] = bool(approval_required)
        if execution_result is not None:
            changes["execution_result"] = _optional_text(execution_result)
        if critic_conclusion is not None:
            changes["critic_conclusion"] = _optional_text(critic_conclusion)
        if data_insufficient is not None:
            changes["data_insufficient"] = bool(data_insufficient)

        next_window_start = changes.get("window_start", current.window_start)
        next_window_end = changes.get("window_end", current.window_end)
        if next_window_end < next_window_start:
            raise ValueError("window_end must be after window_start")
        return self.repository.update(experiment_no, **changes)

    def get_detail(self, experiment_no: str) -> ExperimentDetail:
        experiment = self.repository.get_by_experiment_no(experiment_no)
        history = tuple(self.repository.list_history(experiment_no))
        return ExperimentDetail(
            experiment=experiment,
            history=history,
            result_summary=self.get_result_summary(experiment_no),
        )

    def list_by_strategy_card_ref(self, strategy_card_ref: str) -> tuple[ExperimentRecord, ...]:
        return tuple(self.repository.list_by_strategy_card_ref(strategy_card_ref))

    def list_by_window(
        self,
        *,
        window_start: datetime,
        window_end: datetime,
    ) -> tuple[ExperimentRecord, ...]:
        return tuple(
            self.repository.list_by_window(
                window_start=window_start,
                window_end=window_end,
            )
        )

    def list_all(self) -> tuple[ExperimentRecord, ...]:
        return tuple(self.repository.list_all())

    def link_result_entry(
        self,
        experiment_no: str,
        *,
        entry_no: str,
        link_source: ExperimentResultLinkSource | str,
        linked_by: str,
    ) -> ExperimentResultLinkResult:
        experiment = self.repository.get_by_experiment_no(experiment_no)
        normalized_linked_by = _required_text(linked_by, "linked_by")
        normalized_link_source = _result_link_source(link_source)
        if normalized_link_source == ExperimentResultLinkSource.AUTO:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-auto-result-linking-not-supported",
            )
        if self.ledger_repository is None:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-ledger-repository-required",
            )
        if experiment.status not in self._LINKABLE_STATUSES:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-result-linking-requires-running-status",
            )
        ledger_entry = self.ledger_repository.get_by_entry_no(entry_no)
        if ledger_entry.ledger_type not in self._SHARED_LEDGER_TYPE_WHITELIST:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-result-ledger-type-not-supported",
            )

        existing_links = self.repository.list_result_links_for_entry(entry_no)
        if any(link.experiment_no == experiment_no for link in existing_links):
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-result-entry-already-linked-to-experiment",
                links=tuple(existing_links),
            )
        if existing_links:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-result-entry-already-linked",
                links=tuple(existing_links),
            )

        link = self.repository.create_result_link(
            experiment_no=experiment_no,
            entry_no=entry_no,
            ledger_type=ledger_entry.ledger_type,
            entry_source_type=ledger_entry.source_type,
            entry_source_id=ledger_entry.source_id,
            link_source=normalized_link_source,
            linked_by=normalized_linked_by,
            linked_at=_utc_now(),
        )
        return ExperimentResultLinkResult(
            allowed=True,
            blocking_reason=None,
            link=link,
            links=(link,),
        )

    def configure_shared_attribution(
        self,
        *,
        entry_no: str,
        participant_allocations: list[tuple[str, float]],
        requested_by: str,
        capabilities: tuple[str, ...] = (),
        approve: bool = False,
        link_source: ExperimentResultLinkSource | str = ExperimentResultLinkSource.MANUAL,
    ) -> ExperimentResultLinkResult:
        normalized_requested_by = _required_text(requested_by, "requested_by")
        normalized_link_source = _result_link_source(link_source)
        if normalized_link_source == ExperimentResultLinkSource.AUTO:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-auto-result-linking-not-supported",
            )
        if self.ledger_repository is None:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-ledger-repository-required",
            )

        capability_set = {cap.strip() for cap in capabilities if isinstance(cap, str) and cap.strip()}
        required_capability = GovernanceCapability.APPROVE.value if approve else GovernanceCapability.INITIATE.value
        if required_capability not in capability_set and GovernanceCapability.APPROVE.value not in capability_set:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason=(
                    "experiment-shared-attribution-governance-approve-required"
                    if approve
                    else "experiment-shared-attribution-governance-initiate-required"
                ),
            )

        ledger_entry = self.ledger_repository.get_by_entry_no(entry_no)
        if ledger_entry.ledger_type not in self._SHARED_LEDGER_TYPE_WHITELIST:
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-shared-attribution-ledger-type-not-allowed",
            )

        normalized_allocations = _normalize_shared_allocations(participant_allocations)
        existing_links = self.repository.list_result_links_for_entry(entry_no)
        existing_experiments = {link.experiment_no for link in existing_links}
        allocation_experiments = {experiment_no for experiment_no, _ in normalized_allocations}
        if existing_experiments and not existing_experiments.issubset(allocation_experiments):
            return ExperimentResultLinkResult(
                allowed=False,
                blocking_reason="experiment-shared-attribution-participant-mismatch",
                links=tuple(existing_links),
            )

        links_to_create: list[ExperimentResultLink] = []
        share_group_ref = (
            next((link.shared_group_ref for link in existing_links if link.shared_group_ref), None)
            or f"ESG-{uuid4().hex[:12]}"
        )
        status = SharedAttributionStatus.APPROVED if approve else SharedAttributionStatus.PROPOSED
        include_in_formal_aggregation = approve
        for participant_experiment_no, _ in normalized_allocations:
            experiment = self.repository.get_by_experiment_no(participant_experiment_no)
            if experiment.status not in self._LINKABLE_STATUSES:
                return ExperimentResultLinkResult(
                    allowed=False,
                    blocking_reason="experiment-result-linking-requires-running-status",
                )
            if participant_experiment_no in existing_experiments:
                continue
            links_to_create.append(
                ExperimentResultLink(
                    experiment_no=participant_experiment_no,
                    entry_no=entry_no,
                    ledger_type=ledger_entry.ledger_type,
                    entry_source_type=ledger_entry.source_type,
                    entry_source_id=ledger_entry.source_id,
                    link_source=normalized_link_source,
                    linked_by=normalized_requested_by,
                    linked_at=_utc_now(),
                    shared_group_ref=share_group_ref,
                    shared_attribution_status=status,
                    include_in_formal_aggregation=include_in_formal_aggregation,
                )
            )

        allocations = [
            SharedAttributionAllocation(
                share_group_ref=share_group_ref,
                subject_type="experiment",
                subject_id=participant_experiment_no,
                allocation_percentage=percentage,
            )
            for participant_experiment_no, percentage in normalized_allocations
        ]
        links = self.repository.apply_shared_attribution(
            entry_no=entry_no,
            share_group_ref=share_group_ref,
            status=status,
            include_in_formal_aggregation=include_in_formal_aggregation,
            links_to_create=links_to_create,
            allocations=allocations,
            updated_by=normalized_requested_by,
            updated_at=_utc_now(),
        )
        return ExperimentResultLinkResult(
            allowed=True,
            blocking_reason=None,
            links=tuple(links),
        )

    def get_result_summary(self, experiment_no: str) -> ExperimentResultSummary:
        self.repository.get_by_experiment_no(experiment_no)
        links = tuple(self.repository.list_result_links(experiment_no))
        return ExperimentResultSummary(
            experiment_no=experiment_no,
            links=links,
            completion_mode=_result_completion_mode(links),
        )

    def transition(
        self,
        experiment_no: str,
        *,
        to_status: ExperimentStatus,
        reason: str,
        changed_by: str,
        capabilities: tuple[str, ...] = (),
        execution_result: str | None = None,
        critic_conclusion: str | None = None,
        data_insufficient: bool | None = None,
        approval_ref: str | None = None,
    ) -> ExperimentTransitionResult:
        experiment = self.repository.get_by_experiment_no(experiment_no)
        timestamp = _utc_now()
        normalized_reason = _required_text(reason, "reason")
        normalized_changed_by = _required_text(changed_by, "changed_by")
        normalized_execution_result = _optional_text(execution_result)
        normalized_critic_conclusion = _optional_text(critic_conclusion)
        normalized_data_insufficient = bool(data_insufficient) if data_insufficient is not None else experiment.data_insufficient
        normalized_approval_ref = _optional_text(approval_ref)

        blocking_reason = self._blocking_reason(
            experiment,
            to_status,
            execution_result=normalized_execution_result,
            critic_conclusion=normalized_critic_conclusion,
            data_insufficient=normalized_data_insufficient,
            approval_ref=normalized_approval_ref,
        )
        if blocking_reason is not None:
            return self._blocked_result(
                experiment,
                to_status=to_status,
                reason=normalized_reason,
                changed_by=normalized_changed_by,
                changed_at=timestamp,
                blocking_reason=blocking_reason,
                approval_ref=normalized_approval_ref,
            )

        audit_ref = None
        transition_approval_ref = normalized_approval_ref
        if self._requires_governance(experiment) and to_status in {
            ExperimentStatus.RUNNING,
            ExperimentStatus.STOPPED,
            ExperimentStatus.ROLLEDBACK,
        }:
            protected_result = self._evaluate_transition_governance(
                experiment,
                to_status=to_status,
                changed_by=normalized_changed_by,
                changed_at=timestamp,
                reason=normalized_reason,
                capabilities=capabilities,
            )
            audit_ref = protected_result.audit_ref
            transition_approval_ref = protected_result.approval_ref or normalized_approval_ref
            if not protected_result.allowed:
                return self._blocked_result(
                    experiment,
                    to_status=to_status,
                    reason=normalized_reason,
                    changed_by=normalized_changed_by,
                    changed_at=timestamp,
                    blocking_reason=protected_result.blocking_reason,
                    audit_ref=audit_ref,
                    approval_ref=transition_approval_ref,
                )

        entry = ExperimentTransitionEntry(
            from_status=experiment.status,
            to_status=to_status,
            reason=normalized_reason,
            changed_by=normalized_changed_by,
            changed_at=timestamp,
            blocked=False,
            approval_ref=transition_approval_ref,
            audit_ref=audit_ref,
            metadata={},
        )
        next_execution_result = normalized_execution_result if normalized_execution_result is not None else experiment.execution_result
        next_critic_conclusion = (
            normalized_critic_conclusion if normalized_critic_conclusion is not None else experiment.critic_conclusion
        )
        terminal_reason = normalized_reason if to_status in self._TERMINAL_STATUSES else None
        terminal_at = timestamp if to_status in self._TERMINAL_STATUSES else None
        terminal_by = normalized_changed_by if to_status in self._TERMINAL_STATUSES else None
        updated, history_entry = self.repository.transition_with_history(
            experiment_no,
            entry=entry,
            status=to_status,
            updated_at=timestamp,
            last_transition_at=timestamp,
            last_transition_reason=normalized_reason,
            last_transition_by=normalized_changed_by,
            execution_result=next_execution_result,
            critic_conclusion=next_critic_conclusion,
            data_insufficient=normalized_data_insufficient,
            terminal_reason=terminal_reason,
            terminal_at=terminal_at,
            terminal_by=terminal_by,
        )
        return ExperimentTransitionResult(
            experiment=updated,
            allowed=True,
            blocking_reason=None,
            history_entry=history_entry,
            approval_ref=transition_approval_ref,
            audit_ref=audit_ref,
        )

    def _blocked_result(
        self,
        experiment: ExperimentRecord,
        *,
        to_status: ExperimentStatus,
        reason: str,
        changed_by: str,
        changed_at: datetime,
        blocking_reason: str | None,
        audit_ref: str | None = None,
        approval_ref: str | None = None,
    ) -> ExperimentTransitionResult:
        entry = ExperimentTransitionEntry(
            from_status=experiment.status,
            to_status=to_status,
            reason=reason,
            changed_by=changed_by,
            changed_at=changed_at,
            blocked=True,
            blocking_reason=blocking_reason,
            approval_ref=approval_ref,
            audit_ref=audit_ref,
            metadata={},
        )
        history_entry = self.repository.append_history(experiment.experiment_no, entry)
        return ExperimentTransitionResult(
            experiment=experiment,
            allowed=False,
            blocking_reason=blocking_reason,
            history_entry=history_entry,
            approval_ref=approval_ref,
            audit_ref=audit_ref,
        )

    def _blocking_reason(
        self,
        experiment: ExperimentRecord,
        to_status: ExperimentStatus,
        *,
        execution_result: str | None,
        critic_conclusion: str | None,
        data_insufficient: bool,
        approval_ref: str | None,
    ) -> str | None:
        if to_status == experiment.status:
            return "experiment-status-unchanged"
        if to_status not in self._ALLOWED_TRANSITIONS[experiment.status]:
            return "invalid-experiment-status-transition"
        if experiment.status == ExperimentStatus.DRAFT and to_status == ExperimentStatus.APPROVED:
            if experiment.risk_level != RiskLevel.LOW or experiment.approval_required:
                return "experiment-pending-approval-required"
        if experiment.status == ExperimentStatus.PENDING_APPROVAL and to_status == ExperimentStatus.APPROVED:
            approval_blocking_reason = self._approval_blocking_reason(experiment, approval_ref=approval_ref)
            if approval_blocking_reason is not None:
                return approval_blocking_reason
        if to_status == ExperimentStatus.RUNNING:
            missing_fields = self._missing_running_criteria(experiment)
            if missing_fields:
                return f"experiment-missing-required-fields:{','.join(missing_fields)}"
        if to_status in {ExperimentStatus.COMPLETED, ExperimentStatus.STOPPED}:
            has_result = bool(execution_result or experiment.execution_result)
            has_conclusion = bool(critic_conclusion or experiment.critic_conclusion)
            if not has_result and not has_conclusion and not data_insufficient:
                return "experiment-terminal-outcome-required"
        return None

    def _missing_running_criteria(self, experiment: ExperimentRecord) -> tuple[str, ...]:
        missing = []
        if not experiment.success_criteria:
            missing.append("success_criteria")
        if not experiment.failure_criteria:
            missing.append("failure_criteria")
        return tuple(missing)

    def _requires_governance(self, experiment: ExperimentRecord) -> bool:
        return experiment.risk_level in {RiskLevel.MEDIUM, RiskLevel.HIGH} or experiment.approval_required

    def _approval_blocking_reason(
        self,
        experiment: ExperimentRecord,
        *,
        approval_ref: str | None,
    ) -> str | None:
        if not self._requires_governance(experiment):
            return None
        if approval_ref is None:
            return "experiment-approval-ref-required"
        if self.approval_service is None:
            return "experiment-approval-service-required"
        try:
            detail = self.approval_service.get_request_detail(approval_ref)
        except (LookupError, KeyError):
            return "experiment-approval-not-found"
        if detail.request.subject_type != "experiment" or detail.request.subject_id != experiment.experiment_no:
            return "experiment-approval-subject-mismatch"
        if detail.request.action_type != "approve-experiment-state-transition":
            return "experiment-approval-action-mismatch"
        if detail.request.status != ApprovalStatus.APPROVED:
            return "experiment-approval-not-approved"
        target_status = detail.request.action_payload.get("target_status")
        if target_status != ExperimentStatus.APPROVED.value:
            return "experiment-approval-target-mismatch"
        return None

    def _evaluate_transition_governance(
        self,
        experiment: ExperimentRecord,
        *,
        to_status: ExperimentStatus,
        changed_by: str,
        changed_at: datetime,
        reason: str,
        capabilities: tuple[str, ...],
    ) -> ProtectedActionCheckResult:
        if self.protected_action_service is None:
            return ProtectedActionCheckResult(
                allowed=False,
                blocking_reason="experiment-governance-service-required",
            )
        action_type = self._governance_action_type(to_status)
        return self.protected_action_service.evaluate_action(
            ProtectedActionRequest(
                action_type=action_type,
                action_payload={
                    "experiment_no": experiment.experiment_no,
                    "target_status": to_status.value,
                    "risk_level": experiment.risk_level.value,
                    "approval_required": experiment.approval_required,
                },
                subject_type="experiment",
                subject_id=experiment.experiment_no,
                requested_by=changed_by,
                requested_at=changed_at,
                reason=reason,
            ),
            capabilities=capabilities,
        )

    def _governance_action_type(self, to_status: ExperimentStatus) -> str:
        if to_status == ExperimentStatus.RUNNING:
            return "start-high-risk-experiment"
        if to_status == ExperimentStatus.STOPPED:
            return "stop-high-risk-experiment"
        if to_status == ExperimentStatus.ROLLEDBACK:
            return "rollback-high-risk-experiment"
        raise ValueError(f"unsupported governed transition: {to_status.value}")


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("optional text fields must be strings")
    stripped = value.strip()
    return stripped or None


def _normalize_text_list(values: list[str], field_name: str) -> tuple[str, ...]:
    if not isinstance(values, list):
        raise ValueError(f"{field_name} must be a list of strings")
    normalized = [_required_text(value, field_name) for value in values]
    return tuple(normalized)


def _required_datetime(value: datetime, field_name: str) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(f"{field_name} must be a datetime")
    return value


def _required_non_negative_number(value: float, field_name: str) -> float:
    if not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number")
    if float(value) < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return float(value)


def _risk_level(value: RiskLevel | str) -> RiskLevel:
    if isinstance(value, RiskLevel):
        return value
    return RiskLevel(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _result_link_source(value: ExperimentResultLinkSource | str) -> ExperimentResultLinkSource:
    if isinstance(value, ExperimentResultLinkSource):
        return value
    return ExperimentResultLinkSource(_required_text(value, "link_source").lower())


def _normalize_shared_allocations(values: list[tuple[str, float]]) -> tuple[tuple[str, float], ...]:
    if not isinstance(values, list) or len(values) < 2:
        raise ValueError("shared attribution requires at least two participant allocations")
    normalized: list[tuple[str, float]] = []
    total = 0.0
    seen: set[str] = set()
    for experiment_no, percentage in values:
        normalized_experiment_no = _required_text(experiment_no, "participant_experiment_no")
        if normalized_experiment_no in seen:
            raise ValueError("shared attribution participant experiments must be unique")
        seen.add(normalized_experiment_no)
        normalized_percentage = _required_non_negative_number(percentage, "allocation_percentage")
        normalized.append((normalized_experiment_no, normalized_percentage))
        total += normalized_percentage
    if abs(total - 100.0) > 1e-9:
        raise ValueError("shared attribution allocations must total 100")
    return tuple(normalized)


def _result_completion_mode(links: tuple[ExperimentResultLink, ...]) -> str:
    if not links:
        return "none"
    if any(link.link_source == ExperimentResultLinkSource.AUTO for link in links):
        return "automatic"
    if any(link.link_source == ExperimentResultLinkSource.ADAPTER for link in links):
        return "semi-automatic"
    return "manual"