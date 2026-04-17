from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from src.domain.control.models import GovernanceCapability
from src.domain.replay.models import ReplayDetail
from src.domain.strategy.models import StrategyCardEvidence, StrategyTransitionEntry


class WorkbenchRole(str, Enum):
    OBSERVER = "observer"
    OPERATOR = "operator"
    GOVERNANCE_INITIATOR = "governance-initiator"
    GOVERNANCE_APPROVER = "governance-approver"
    GOVERNANCE_CONFIRMER = "governance-confirmer"


class WorkbenchViewKey(str, Enum):
    MARKET_LEDGER = "market-ledger"
    CEU = "ceu"
    STRATEGY = "strategy"
    EXPERIMENT = "experiment"
    STATE_SNAPSHOT = "state-snapshot"
    CRITIC_REPLAY = "critic-replay"
    APPROVAL_CONTROL = "approval-control"
    ARCHIVE_STAGE = "archive-stage"


class StrategyArchiveCategory(str, Enum):
    CURRENT_MAIN = "current-main"
    HISTORICAL_HIGH_PERFORMANCE = "historical-high-performance"
    FROZEN = "frozen"
    RETIRED = "retired"


@dataclass(frozen=True)
class WorkbenchNavigationItem:
    view_key: WorkbenchViewKey
    label: str
    list_route: str
    detail_route: str
    subject_type: str


@dataclass(frozen=True)
class WorkbenchRoleProfile:
    role: WorkbenchRole
    label: str
    governance_capabilities: tuple[GovernanceCapability, ...] = ()
    can_operate: bool = False


@dataclass(frozen=True)
class WorkbenchViewAccess:
    item: WorkbenchNavigationItem
    role: WorkbenchRole
    available_actions: tuple[str, ...]
    governance_capabilities: tuple[GovernanceCapability, ...] = ()


@dataclass(frozen=True)
class WorkbenchUserRoleAssignment:
    user_id: str
    role: WorkbenchRole
    assigned_by: str
    assigned_at: datetime


@dataclass(frozen=True)
class GovernancePathCheck:
    allowed: bool
    blocking_reason: str | None
    required_roles: tuple[WorkbenchRole, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class WorkbenchRelatedRef:
    view_key: WorkbenchViewKey
    record_ref: str
    label: str


@dataclass(frozen=True)
class WorkbenchObjectSummary:
    view_key: WorkbenchViewKey
    record_ref: str
    title: str
    status: str
    updated_at: datetime
    recent_result: str | None = None
    related_refs: tuple[WorkbenchRelatedRef, ...] = field(default_factory=tuple)
    available_actions: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class WorkbenchObjectChangeAudit:
    audit_no: str
    view_key: WorkbenchViewKey
    record_ref: str
    action: str
    changed_by: str
    reason: str
    changed_at: datetime
    outcome: str
    expected_updated_at: datetime | None = None
    actual_updated_at: datetime | None = None
    blocking_reason: str | None = None


@dataclass(frozen=True)
class WorkbenchObjectDetail:
    summary: WorkbenchObjectSummary
    fields: dict[str, object]
    audits: tuple[WorkbenchObjectChangeAudit, ...] = field(default_factory=tuple)


class WorkbenchConcurrencyConflictError(ValueError):
    def __init__(
        self,
        *,
        view_key: WorkbenchViewKey,
        record_ref: str,
        expected_updated_at: datetime,
        actual_updated_at: datetime,
    ) -> None:
        self.view_key = view_key
        self.record_ref = record_ref
        self.expected_updated_at = expected_updated_at
        self.actual_updated_at = actual_updated_at
        super().__init__(f"{view_key.value}:{record_ref} version conflict")


@dataclass(frozen=True)
class StrategyArchiveSummary:
    record_no: str
    category: StrategyArchiveCategory
    card_no: str
    track: str
    strategy_status: str
    updated_at: datetime
    last_transition_reason: str
    recent_result: str | None = None
    replay_ref: str | None = None


@dataclass(frozen=True)
class StrategyArchiveDetail:
    summary: StrategyArchiveSummary
    latest_result_evidence: StrategyCardEvidence | None
    transition_history: tuple[StrategyTransitionEntry, ...]
    replay: ReplayDetail
    associated_experiment_refs: tuple[str, ...] = field(default_factory=tuple)