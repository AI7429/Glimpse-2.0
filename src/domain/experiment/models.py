from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from src.domain.approval.models import RiskLevel


class ExperimentStatus(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending-approval"
    APPROVED = "approved"
    RUNNING = "running"
    COMPLETED = "completed"
    STOPPED = "stopped"
    ROLLEDBACK = "rolledback"


class ExperimentResultLinkSource(str, Enum):
    MANUAL = "manual"
    ADAPTER = "adapter"
    AUTO = "auto"


class SharedAttributionStatus(str, Enum):
    NONE = "none"
    PROPOSED = "proposed"
    APPROVED = "approved"


@dataclass(frozen=True)
class ExperimentDraft:
    hypothesis: str
    ceu_ref: str
    strategy_card_ref: str
    window_start: datetime
    window_end: datetime
    budget_limit: float
    success_criteria: tuple[str, ...]
    failure_criteria: tuple[str, ...]
    risk_level: RiskLevel
    approval_required: bool
    execution_result: str | None
    critic_conclusion: str | None
    data_insufficient: bool
    created_by: str
    status: ExperimentStatus = ExperimentStatus.DRAFT
    last_transition_reason: str = "created"
    last_transition_by: str | None = None
    terminal_reason: str | None = None
    terminal_at: datetime | None = None
    terminal_by: str | None = None


@dataclass(frozen=True)
class ExperimentRecord:
    id: str
    experiment_no: str
    hypothesis: str
    ceu_ref: str
    strategy_card_ref: str
    window_start: datetime
    window_end: datetime
    budget_limit: float
    success_criteria: tuple[str, ...]
    failure_criteria: tuple[str, ...]
    risk_level: RiskLevel
    approval_required: bool
    execution_result: str | None
    critic_conclusion: str | None
    data_insufficient: bool
    status: ExperimentStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    last_transition_at: datetime
    last_transition_reason: str
    last_transition_by: str | None
    terminal_reason: str | None = None
    terminal_at: datetime | None = None
    terminal_by: str | None = None


@dataclass(frozen=True)
class ExperimentTransitionEntry:
    from_status: ExperimentStatus
    to_status: ExperimentStatus
    reason: str
    changed_by: str
    changed_at: datetime
    blocked: bool
    blocking_reason: str | None = None
    approval_ref: str | None = None
    audit_ref: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ExperimentTransitionResult:
    experiment: ExperimentRecord
    allowed: bool
    blocking_reason: str | None
    history_entry: ExperimentTransitionEntry
    approval_ref: str | None = None
    audit_ref: str | None = None


@dataclass(frozen=True)
class ExperimentDetail:
    experiment: ExperimentRecord
    history: tuple[ExperimentTransitionEntry, ...]
    result_summary: ExperimentResultSummary | None = None


@dataclass(frozen=True)
class SharedAttributionAllocation:
    share_group_ref: str
    subject_type: str
    subject_id: str
    allocation_percentage: float


@dataclass(frozen=True)
class ExperimentResultLink:
    experiment_no: str
    entry_no: str
    ledger_type: str
    entry_source_type: str
    entry_source_id: str
    link_source: ExperimentResultLinkSource
    linked_by: str
    linked_at: datetime
    shared_group_ref: str | None = None
    shared_attribution_status: SharedAttributionStatus = SharedAttributionStatus.NONE
    include_in_formal_aggregation: bool = True
    allocations: tuple[SharedAttributionAllocation, ...] = ()


@dataclass(frozen=True)
class ExperimentResultSummary:
    experiment_no: str
    links: tuple[ExperimentResultLink, ...]
    completion_mode: str


@dataclass(frozen=True)
class ExperimentResultLinkResult:
    allowed: bool
    blocking_reason: str | None
    link: ExperimentResultLink | None = None
    links: tuple[ExperimentResultLink, ...] = ()