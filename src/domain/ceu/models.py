from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus


class CEUStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"
    NEEDS_COMPLETION = "needs-completion"
    NEEDS_GOVERNANCE = "needs-governance"


@dataclass(frozen=True)
class CEUGovernanceSnapshot:
    responsible_party: str | None = None
    missing_items: tuple[str, ...] = ()
    review_due_at: datetime | None = None
    governance_status: str | None = None
    governance_priority: str | None = None
    retry_blocked: bool = False
    escalated_at: datetime | None = None
    escalation_reason: str | None = None


@dataclass(frozen=True)
class CEULedgerSummary:
    performance_summary: dict[str, Any] = field(default_factory=dict)
    risk_summary: dict[str, Any] = field(default_factory=dict)
    labor_summary: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CEUDraft:
    hypothesis: str
    parent_asset_ref: str
    target_frontstage: str
    platform_variants: tuple[dict[str, Any], ...]
    relationship_summary: dict[str, Any]
    owner: str | None
    created_by: str
    status: CEUStatus = CEUStatus.ACTIVE
    governance: CEUGovernanceSnapshot = field(default_factory=CEUGovernanceSnapshot)
    last_status_change_reason: str = "created"
    last_status_changed_by: str | None = None


@dataclass(frozen=True)
class CEURecord:
    id: str
    ceu_no: str
    hypothesis: str
    parent_asset_ref: str
    target_frontstage: str
    platform_variants: tuple[dict[str, Any], ...]
    relationship_summary: dict[str, Any]
    owner: str | None
    created_by: str
    status: CEUStatus
    governance: CEUGovernanceSnapshot
    created_at: datetime
    updated_at: datetime
    last_status_change_at: datetime
    last_status_change_reason: str
    last_status_changed_by: str | None


@dataclass(frozen=True)
class CEUDetail:
    ceu: CEURecord
    performance_summary: dict[str, Any]
    risk_summary: dict[str, Any]
    labor_summary: dict[str, Any]
    association_completeness: "CEUAssociationCompleteness" = field(default_factory=lambda: CEUAssociationCompleteness())


@dataclass(frozen=True)
class CEURestoreResult:
    ceu: CEURecord
    restored: bool
    missing_items: tuple[str, ...]
    responsible_party: str | None
    review_due_at: datetime | None
    governance_status: str | None
    retry_blocked: bool


@dataclass(frozen=True)
class CEUStrategyAssociation:
    ceu_no: str
    strategy_card_no: str
    associated_by: str
    associated_at: datetime
    association_reason: str


@dataclass(frozen=True)
class CEUAssociationCompleteness:
    has_valid_association: bool = False
    blocking_reason: str | None = None
    missing_items: tuple[str, ...] = ()


@dataclass(frozen=True)
class CEUAssociatedStrategyView:
    card_no: str
    status: StrategyCardStatus | None
    latest_result_evidence: StrategyCardEvidence | None
    last_transition_reason: str | None
    associated_at: datetime
    association_reason: str
    link_ref: str


@dataclass(frozen=True)
class StrategyAssociatedCEUView:
    ceu_no: str
    status: CEUStatus
    performance_summary: dict[str, Any]
    risk_summary: dict[str, Any]
    governance_snapshot: CEUGovernanceSnapshot
    associated_at: datetime
    association_reason: str


@dataclass(frozen=True)
class CEURelationshipDetail:
    ceu: CEURecord
    performance_summary: dict[str, Any]
    risk_summary: dict[str, Any]
    labor_summary: dict[str, Any]
    associated_strategies: tuple[CEUAssociatedStrategyView, ...]
    association_completeness: CEUAssociationCompleteness


@dataclass(frozen=True)
class StrategyRelationshipDetail:
    card_no: str
    status: StrategyCardStatus
    latest_result_evidence: StrategyCardEvidence | None
    last_transition_reason: str
    associated_ceus: tuple[StrategyAssociatedCEUView, ...]


@dataclass(frozen=True)
class CEURelationshipGovernanceItem:
    ceu: CEURecord
    governance: CEUGovernanceSnapshot
    association_completeness: CEUAssociationCompleteness