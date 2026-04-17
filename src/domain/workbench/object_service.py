from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from src.domain.approval.models import RiskLevel
from src.domain.ceu.models import CEUDetail, CEURecord, CEUStrategyAssociation
from src.domain.experiment.models import ExperimentDetail, ExperimentRecord
from src.domain.ledger.models import LedgerEntry, LedgerEntryDetail
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardRecord, StrategyCardStatus
from src.domain.workbench.models import (
    WorkbenchConcurrencyConflictError,
    WorkbenchObjectDetail,
    WorkbenchObjectSummary,
    WorkbenchRelatedRef,
    WorkbenchViewKey,
)
from src.domain.workbench.service import WorkbenchService


class LedgerRepositoryPort(Protocol):
    def list_all(self) -> list[LedgerEntry]:
        ...

    def get_entry_detail(self, entry_no: str) -> LedgerEntryDetail:
        ...


class CEUServicePort(Protocol):
    def list_all(self) -> list[CEURecord] | tuple[CEURecord, ...]:
        ...

    def get_detail(self, ceu_no: str) -> CEUDetail:
        ...

    def create(self, **kwargs: Any) -> CEURecord:
        ...

    def update(self, ceu_no: str, **kwargs: Any) -> CEURecord:
        ...


class StrategyServicePort(Protocol):
    def list_all(self) -> list[StrategyCardRecord] | tuple[StrategyCardRecord, ...]:
        ...

    def get_detail(self, card_no: str) -> StrategyCardRecord:
        ...

    def list_history(self, card_no: str):
        ...

    def create(self, **kwargs: Any) -> StrategyCardRecord:
        ...

    def update(self, card_no: str, **kwargs: Any) -> StrategyCardRecord:
        ...


class ExperimentServicePort(Protocol):
    def list_all(self) -> list[ExperimentRecord] | tuple[ExperimentRecord, ...]:
        ...

    def get_detail(self, experiment_no: str) -> ExperimentDetail:
        ...

    def create(self, **kwargs: Any) -> ExperimentRecord:
        ...

    def update(self, experiment_no: str, **kwargs: Any) -> ExperimentRecord:
        ...


class AssociationRepositoryPort(Protocol):
    def list_by_ceu(self, ceu_no: str) -> list[CEUStrategyAssociation]:
        ...

    def list_by_strategy_card(self, strategy_card_no: str) -> list[CEUStrategyAssociation]:
        ...


class WorkbenchAuditRepositoryPort(Protocol):
    def create_object_change_audit(self, **kwargs: Any):
        ...

    def list_object_change_audits(self, *, view_key: WorkbenchViewKey | str, record_ref: str):
        ...


class WorkbenchObjectViewService:
    _SUPPORTED_VIEWS = {
        WorkbenchViewKey.MARKET_LEDGER,
        WorkbenchViewKey.CEU,
        WorkbenchViewKey.STRATEGY,
        WorkbenchViewKey.EXPERIMENT,
    }

    def __init__(
        self,
        *,
        workbench_service: WorkbenchService,
        audit_repository: WorkbenchAuditRepositoryPort,
        ledger_repository: LedgerRepositoryPort,
        ceu_service: CEUServicePort,
        strategy_service: StrategyServicePort,
        experiment_service: ExperimentServicePort,
        association_repository: AssociationRepositoryPort,
    ) -> None:
        self.workbench_service = workbench_service
        self.audit_repository = audit_repository
        self.ledger_repository = ledger_repository
        self.ceu_service = ceu_service
        self.strategy_service = strategy_service
        self.experiment_service = experiment_service
        self.association_repository = association_repository

    def list_objects(self, *, user_id: str, view_key: WorkbenchViewKey | str) -> tuple[WorkbenchObjectSummary, ...]:
        access = self._view_access(user_id, view_key)
        target = access.item.view_key
        if target == WorkbenchViewKey.MARKET_LEDGER:
            return tuple(self._ledger_summary(entry, access.available_actions) for entry in self.ledger_repository.list_all())
        if target == WorkbenchViewKey.CEU:
            return tuple(self._ceu_summary(self.ceu_service.get_detail(record.ceu_no), access.available_actions) for record in self.ceu_service.list_all())
        if target == WorkbenchViewKey.STRATEGY:
            return tuple(self._strategy_summary(record, access.available_actions) for record in self.strategy_service.list_all())
        if target == WorkbenchViewKey.EXPERIMENT:
            return tuple(self._experiment_summary(record, access.available_actions) for record in self.experiment_service.list_all())
        raise ValueError("workbench-object-view-not-supported")

    def get_object_detail(
        self,
        *,
        user_id: str,
        view_key: WorkbenchViewKey | str,
        record_ref: str,
    ) -> WorkbenchObjectDetail:
        access = self._view_access(user_id, view_key)
        target = access.item.view_key
        audits = tuple(self.audit_repository.list_object_change_audits(view_key=target, record_ref=record_ref))
        if target == WorkbenchViewKey.MARKET_LEDGER:
            detail = self.ledger_repository.get_entry_detail(record_ref)
            summary = self._ledger_detail_summary(detail, access.available_actions)
            return WorkbenchObjectDetail(
                summary=summary,
                fields={
                    "ledger_type": detail.ledger_type,
                    "source_type": detail.source_type,
                    "source_id": detail.source_id,
                    "duplicate_status": detail.duplicate_status,
                    "include_in_aggregation": detail.include_in_aggregation,
                    "adapter_id": detail.adapter_id,
                    "source_event_id": detail.source_event_id,
                    "source_batch_id": detail.source_batch_id,
                    "original_source_summary": detail.original_source_summary,
                    "duplicate_group_id": detail.duplicate_group_id,
                    "duplicate_note": detail.duplicate_note,
                    "created_by": detail.created_by,
                    "occurred_at": detail.occurred_at,
                    "recorded_at": detail.recorded_at,
                },
                audits=audits,
            )
        if target == WorkbenchViewKey.CEU:
            detail = self.ceu_service.get_detail(record_ref)
            return WorkbenchObjectDetail(
                summary=self._ceu_summary(detail, access.available_actions),
                fields={
                    "hypothesis": detail.ceu.hypothesis,
                    "parent_asset_ref": detail.ceu.parent_asset_ref,
                    "target_frontstage": detail.ceu.target_frontstage,
                    "platform_variants": detail.ceu.platform_variants,
                    "relationship_summary": detail.ceu.relationship_summary,
                    "owner": detail.ceu.owner,
                    "performance_summary": detail.performance_summary,
                    "risk_summary": detail.risk_summary,
                    "labor_summary": detail.labor_summary,
                    "association_completeness": detail.association_completeness,
                    "last_status_change_reason": detail.ceu.last_status_change_reason,
                    "last_status_changed_by": detail.ceu.last_status_changed_by,
                },
                audits=audits,
            )
        if target == WorkbenchViewKey.STRATEGY:
            record = self.strategy_service.get_detail(record_ref)
            return WorkbenchObjectDetail(
                summary=self._strategy_summary(record, access.available_actions),
                fields={
                    "track": record.track,
                    "platforms": record.platforms,
                    "frontstage_roles": record.frontstage_roles,
                    "content_format": record.content_format,
                    "revenue_path": record.revenue_path,
                    "known_risks": record.known_risks,
                    "latest_result_evidence": record.latest_result_evidence,
                    "last_transition_reason": record.last_transition_reason,
                    "last_transition_by": record.last_transition_by,
                    "history": tuple(self.strategy_service.list_history(record_ref)),
                },
                audits=audits,
            )
        if target == WorkbenchViewKey.EXPERIMENT:
            detail = self.experiment_service.get_detail(record_ref)
            return WorkbenchObjectDetail(
                summary=self._experiment_summary(detail.experiment, access.available_actions),
                fields={
                    "hypothesis": detail.experiment.hypothesis,
                    "ceu_ref": detail.experiment.ceu_ref,
                    "strategy_card_ref": detail.experiment.strategy_card_ref,
                    "window_start": detail.experiment.window_start,
                    "window_end": detail.experiment.window_end,
                    "budget_limit": detail.experiment.budget_limit,
                    "success_criteria": detail.experiment.success_criteria,
                    "failure_criteria": detail.experiment.failure_criteria,
                    "risk_level": detail.experiment.risk_level,
                    "approval_required": detail.experiment.approval_required,
                    "execution_result": detail.experiment.execution_result,
                    "critic_conclusion": detail.experiment.critic_conclusion,
                    "data_insufficient": detail.experiment.data_insufficient,
                    "history": detail.history,
                    "result_summary": detail.result_summary,
                },
                audits=audits,
            )
        raise ValueError("workbench-object-view-not-supported")

    def create_object(
        self,
        *,
        user_id: str,
        view_key: WorkbenchViewKey | str,
        payload: dict[str, Any],
        reason: str,
    ) -> WorkbenchObjectDetail:
        target = self._operable_view(view_key, user_id)
        normalized_reason = _required_text(reason, "reason")
        if target == WorkbenchViewKey.CEU:
            record = self.ceu_service.create(
                hypothesis=_required_text(payload.get("hypothesis"), "hypothesis"),
                parent_asset_ref=_required_text(payload.get("parent_asset_ref"), "parent_asset_ref"),
                target_frontstage=_required_text(payload.get("target_frontstage"), "target_frontstage"),
                platform_variants=_required_list(payload.get("platform_variants"), "platform_variants"),
                relationship_summary=_required_dict(payload.get("relationship_summary"), "relationship_summary"),
                owner=_optional_text(payload.get("owner")),
                created_by=user_id,
            )
            self._audit_success(target, record.ceu_no, "create", user_id, normalized_reason, record.updated_at)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.ceu_no)
        if target == WorkbenchViewKey.STRATEGY:
            record = self.strategy_service.create(
                track=_required_text(payload.get("track"), "track"),
                platforms=_required_list(payload.get("platforms"), "platforms"),
                frontstage_roles=_required_list(payload.get("frontstage_roles"), "frontstage_roles"),
                content_format=_required_text(payload.get("content_format"), "content_format"),
                revenue_path=_required_text(payload.get("revenue_path"), "revenue_path"),
                known_risks=_required_list(payload.get("known_risks"), "known_risks"),
                created_by=user_id,
                initial_status=_optional_enum(payload.get("initial_status"), StrategyCardStatus),
                initial_basis=_optional_evidence(payload.get("initial_basis")),
            )
            self._audit_success(target, record.card_no, "create", user_id, normalized_reason, record.updated_at)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.card_no)
        if target == WorkbenchViewKey.EXPERIMENT:
            ceu_ref = _required_text(payload.get("ceu_ref"), "ceu_ref")
            strategy_card_ref = _required_text(payload.get("strategy_card_ref"), "strategy_card_ref")
            self._validate_experiment_links(ceu_ref=ceu_ref, strategy_card_ref=strategy_card_ref)
            record = self.experiment_service.create(
                hypothesis=_required_text(payload.get("hypothesis"), "hypothesis"),
                ceu_ref=ceu_ref,
                strategy_card_ref=strategy_card_ref,
                window_start=_required_datetime(payload.get("window_start"), "window_start"),
                window_end=_required_datetime(payload.get("window_end"), "window_end"),
                budget_limit=_required_float(payload.get("budget_limit"), "budget_limit"),
                success_criteria=_required_list(payload.get("success_criteria"), "success_criteria"),
                failure_criteria=_required_list(payload.get("failure_criteria"), "failure_criteria"),
                risk_level=_required_risk_level(payload.get("risk_level")),
                approval_required=bool(payload.get("approval_required", False)),
                created_by=user_id,
                execution_result=_optional_text(payload.get("execution_result")),
                critic_conclusion=_optional_text(payload.get("critic_conclusion")),
                data_insufficient=bool(payload.get("data_insufficient", False)),
            )
            self._audit_success(target, record.experiment_no, "create", user_id, normalized_reason, record.updated_at)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.experiment_no)
        raise ValueError("workbench-ledger-edit-not-supported")

    def update_object(
        self,
        *,
        user_id: str,
        view_key: WorkbenchViewKey | str,
        record_ref: str,
        payload: dict[str, Any],
        expected_updated_at: datetime | str,
        reason: str,
    ) -> WorkbenchObjectDetail:
        target = self._operable_view(view_key, user_id)
        if target == WorkbenchViewKey.MARKET_LEDGER:
            raise ValueError("workbench-ledger-edit-not-supported")
        normalized_reason = _required_text(reason, "reason")
        expected = _required_datetime(expected_updated_at, "expected_updated_at")
        if target == WorkbenchViewKey.CEU:
            current = self.ceu_service.get_detail(record_ref).ceu
            self._ensure_expected_version(target, current.ceu_no, expected, current.updated_at, user_id, normalized_reason)
            record = self.ceu_service.update(
                record_ref,
                hypothesis=_optional_text(payload.get("hypothesis")),
                parent_asset_ref=_optional_text(payload.get("parent_asset_ref")),
                target_frontstage=_optional_text(payload.get("target_frontstage")),
                platform_variants=payload.get("platform_variants"),
                relationship_summary=payload.get("relationship_summary"),
                owner=_optional_text(payload.get("owner")),
                updated_by=user_id,
                reason=normalized_reason,
            )
            self._audit_success(target, record.ceu_no, "update", user_id, normalized_reason, record.updated_at, expected)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.ceu_no)
        if target == WorkbenchViewKey.STRATEGY:
            current = self.strategy_service.get_detail(record_ref)
            self._ensure_expected_version(target, current.card_no, expected, current.updated_at, user_id, normalized_reason)
            record = self.strategy_service.update(
                record_ref,
                track=_optional_text(payload.get("track")),
                platforms=payload.get("platforms"),
                frontstage_roles=payload.get("frontstage_roles"),
                content_format=_optional_text(payload.get("content_format")),
                revenue_path=_optional_text(payload.get("revenue_path")),
                known_risks=payload.get("known_risks"),
                latest_result_evidence=_optional_evidence(payload.get("latest_result_evidence")),
                updated_by=user_id,
                reason=normalized_reason,
            )
            self._audit_success(target, record.card_no, "update", user_id, normalized_reason, record.updated_at, expected)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.card_no)
        if target == WorkbenchViewKey.EXPERIMENT:
            current = self.experiment_service.get_detail(record_ref).experiment
            self._ensure_expected_version(target, current.experiment_no, expected, current.updated_at, user_id, normalized_reason)
            ceu_ref = _optional_text(payload.get("ceu_ref")) or current.ceu_ref
            strategy_card_ref = _optional_text(payload.get("strategy_card_ref")) or current.strategy_card_ref
            self._validate_experiment_links(ceu_ref=ceu_ref, strategy_card_ref=strategy_card_ref)
            record = self.experiment_service.update(
                record_ref,
                hypothesis=_optional_text(payload.get("hypothesis")),
                ceu_ref=_optional_text(payload.get("ceu_ref")),
                strategy_card_ref=_optional_text(payload.get("strategy_card_ref")),
                window_start=_optional_datetime(payload.get("window_start")),
                window_end=_optional_datetime(payload.get("window_end")),
                budget_limit=_optional_float(payload.get("budget_limit")),
                success_criteria=payload.get("success_criteria"),
                failure_criteria=payload.get("failure_criteria"),
                approval_required=payload.get("approval_required"),
                execution_result=_optional_text(payload.get("execution_result")),
                critic_conclusion=_optional_text(payload.get("critic_conclusion")),
                data_insufficient=payload.get("data_insufficient"),
                updated_by=user_id,
                reason=normalized_reason,
            )
            self._audit_success(target, record.experiment_no, "update", user_id, normalized_reason, record.updated_at, expected)
            return self.get_object_detail(user_id=user_id, view_key=target, record_ref=record.experiment_no)
        raise ValueError("workbench-object-view-not-supported")

    def _view_access(self, user_id: str, view_key: WorkbenchViewKey | str):
        target = _view_key(view_key)
        if target not in self._SUPPORTED_VIEWS:
            raise ValueError("workbench-object-view-not-supported")
        if not self.workbench_service.can_access_view(user_id, target):
            raise PermissionError("workbench-view-access-denied")
        return self.workbench_service.get_view_access(user_id, target)

    def _operable_view(self, view_key: WorkbenchViewKey | str, user_id: str) -> WorkbenchViewKey:
        access = self._view_access(user_id, view_key)
        if "operate" not in access.available_actions:
            raise PermissionError("workbench-operate-capability-required")
        return access.item.view_key

    def _ensure_expected_version(
        self,
        view_key: WorkbenchViewKey,
        record_ref: str,
        expected_updated_at: datetime,
        actual_updated_at: datetime,
        user_id: str,
        reason: str,
    ) -> None:
        if actual_updated_at != expected_updated_at:
            self.audit_repository.create_object_change_audit(
                view_key=view_key,
                record_ref=record_ref,
                action="update",
                changed_by=user_id,
                reason=reason,
                outcome="blocked",
                expected_updated_at=expected_updated_at,
                actual_updated_at=actual_updated_at,
                blocking_reason="workbench-version-conflict",
            )
            raise WorkbenchConcurrencyConflictError(
                view_key=view_key,
                record_ref=record_ref,
                expected_updated_at=expected_updated_at,
                actual_updated_at=actual_updated_at,
            )

    def _audit_success(
        self,
        view_key: WorkbenchViewKey,
        record_ref: str,
        action: str,
        user_id: str,
        reason: str,
        actual_updated_at: datetime,
        expected_updated_at: datetime | None = None,
    ):
        self.audit_repository.create_object_change_audit(
            view_key=view_key,
            record_ref=record_ref,
            action=action,
            changed_by=user_id,
            reason=reason,
            outcome="success",
            expected_updated_at=expected_updated_at,
            actual_updated_at=actual_updated_at,
        )

    def _validate_experiment_links(self, *, ceu_ref: str, strategy_card_ref: str) -> None:
        try:
            self.ceu_service.get_detail(ceu_ref)
            self.strategy_service.get_detail(strategy_card_ref)
        except LookupError as exc:
            raise ValueError("workbench-object-reference-not-found") from exc
        associations = self.association_repository.list_by_ceu(ceu_ref)
        if not any(item.strategy_card_no == strategy_card_ref for item in associations):
            raise ValueError("workbench-experiment-ceu-strategy-association-required")

    def _ledger_summary(self, entry: LedgerEntry, available_actions: tuple[str, ...]) -> WorkbenchObjectSummary:
        return WorkbenchObjectSummary(
            view_key=WorkbenchViewKey.MARKET_LEDGER,
            record_ref=entry.entry_no,
            title=f"{entry.ledger_type}:{entry.entry_no}",
            status=entry.duplicate_status,
            updated_at=entry.created_at,
            recent_result=entry.source_metadata.get("original_source_summary") or f"{entry.source_type}:{entry.source_id}",
            related_refs=_infer_related_refs(entry.source_id),
            available_actions=tuple(action for action in available_actions if action.startswith("view-")),
        )

    def _ledger_detail_summary(self, detail: LedgerEntryDetail, available_actions: tuple[str, ...]) -> WorkbenchObjectSummary:
        return WorkbenchObjectSummary(
            view_key=WorkbenchViewKey.MARKET_LEDGER,
            record_ref=detail.entry_no,
            title=f"{detail.ledger_type}:{detail.entry_no}",
            status=detail.duplicate_status,
            updated_at=detail.recorded_at,
            recent_result=detail.original_source_summary or f"{detail.source_type}:{detail.source_id}",
            related_refs=_infer_related_refs(detail.source_id),
            available_actions=tuple(action for action in available_actions if action.startswith("view-")),
        )

    def _ceu_summary(self, detail: CEUDetail, available_actions: tuple[str, ...]) -> WorkbenchObjectSummary:
        performance = detail.performance_summary.get("net_profit")
        related_refs = tuple(
            WorkbenchRelatedRef(
                view_key=WorkbenchViewKey.STRATEGY,
                record_ref=item.strategy_card_no,
                label=item.strategy_card_no,
            )
            for item in self.association_repository.list_by_ceu(detail.ceu.ceu_no)
        )
        return WorkbenchObjectSummary(
            view_key=WorkbenchViewKey.CEU,
            record_ref=detail.ceu.ceu_no,
            title=detail.ceu.hypothesis,
            status=detail.ceu.status.value,
            updated_at=detail.ceu.updated_at,
            recent_result=f"net-profit={performance}" if performance is not None else detail.ceu.last_status_change_reason,
            related_refs=related_refs,
            available_actions=available_actions,
        )

    def _strategy_summary(self, record: StrategyCardRecord, available_actions: tuple[str, ...]) -> WorkbenchObjectSummary:
        related_refs = tuple(
            WorkbenchRelatedRef(
                view_key=WorkbenchViewKey.CEU,
                record_ref=item.ceu_no,
                label=item.ceu_no,
            )
            for item in self.association_repository.list_by_strategy_card(record.card_no)
        )
        return WorkbenchObjectSummary(
            view_key=WorkbenchViewKey.STRATEGY,
            record_ref=record.card_no,
            title=record.track,
            status=record.status.value,
            updated_at=record.updated_at,
            recent_result=record.latest_result_evidence.summary if record.latest_result_evidence else record.last_transition_reason,
            related_refs=related_refs,
            available_actions=available_actions,
        )

    def _experiment_summary(self, record: ExperimentRecord, available_actions: tuple[str, ...]) -> WorkbenchObjectSummary:
        related_refs = (
            WorkbenchRelatedRef(WorkbenchViewKey.CEU, record.ceu_ref, record.ceu_ref),
            WorkbenchRelatedRef(WorkbenchViewKey.STRATEGY, record.strategy_card_ref, record.strategy_card_ref),
        )
        return WorkbenchObjectSummary(
            view_key=WorkbenchViewKey.EXPERIMENT,
            record_ref=record.experiment_no,
            title=record.hypothesis,
            status=record.status.value,
            updated_at=record.updated_at,
            recent_result=record.execution_result or record.critic_conclusion or record.last_transition_reason,
            related_refs=related_refs,
            available_actions=available_actions,
        )


def _required_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    return _required_text(value, "value")


def _required_list(value: Any, field_name: str) -> list[Any]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field_name} must not be empty")
    return value


def _required_dict(value: Any, field_name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} is required")
    return value


def _required_datetime(value: Any, field_name: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        return datetime.fromisoformat(value)
    raise ValueError(f"{field_name} is required")


def _optional_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    return _required_datetime(value, "value")


def _required_float(value: Any, field_name: str) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    raise ValueError(f"{field_name} is required")


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return _required_float(value, "value")


def _required_risk_level(value: Any) -> RiskLevel:
    if isinstance(value, RiskLevel):
        return value
    return RiskLevel(_required_text(value, "risk_level"))


def _optional_evidence(value: Any) -> StrategyCardEvidence | None:
    if value is None:
        return None
    if isinstance(value, StrategyCardEvidence):
        return value
    if isinstance(value, dict):
        return StrategyCardEvidence(
            source_type=_required_text(value.get("source_type"), "source_type"),
            source_ref=_required_text(value.get("source_ref"), "source_ref"),
            summary=_required_text(value.get("summary"), "summary"),
            thirty_day_win_rate=value.get("thirty_day_win_rate"),
            thirty_day_profit_contribution=value.get("thirty_day_profit_contribution"),
        )
    raise ValueError("latest_result_evidence is invalid")


def _optional_enum(value: Any, enum_type):
    if value is None:
        return None
    if isinstance(value, enum_type):
        return value
    return enum_type(_required_text(value, "enum_value"))


def _view_key(value: WorkbenchViewKey | str) -> WorkbenchViewKey:
    if isinstance(value, WorkbenchViewKey):
        return value
    return WorkbenchViewKey(_required_text(value, "view_key"))


def _infer_related_refs(source_id: str) -> tuple[WorkbenchRelatedRef, ...]:
    if source_id.startswith("CEU-"):
        return (WorkbenchRelatedRef(WorkbenchViewKey.CEU, source_id, source_id),)
    if source_id.startswith("STR-"):
        return (WorkbenchRelatedRef(WorkbenchViewKey.STRATEGY, source_id, source_id),)
    if source_id.startswith("EXP-"):
        return (WorkbenchRelatedRef(WorkbenchViewKey.EXPERIMENT, source_id, source_id),)
    return ()