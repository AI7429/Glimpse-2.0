from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    CONTEXT_INVALIDATED = "context-invalidated"


class ApprovalDecisionType(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    RESUBMITTED = "resubmitted"
    EXPIRED = "expired"
    CONTEXT_INVALIDATED = "context-invalidated"
    GOVERNANCE_ADJUDICATED = "governance-adjudicated"


@dataclass(frozen=True)
class ApprovalAction:
    action_type: str
    action_payload: dict[str, Any] = field(default_factory=dict)
    subject_type: str = "system"
    subject_id: str = "system"
    requested_by: str = "system"
    requested_at: datetime | None = None


@dataclass(frozen=True)
class ApprovalRequestDraft:
    request_type: str
    risk_level: RiskLevel
    subject_type: str
    subject_id: str
    action_type: str
    action_payload: dict[str, Any]
    action_requested_by: str
    action_requested_at: datetime
    required_approvals: int
    status: ApprovalStatus
    created_by: str
    source_approval_no: str | None = None


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    approval_no: str
    request_type: str
    risk_level: RiskLevel
    subject_type: str
    subject_id: str
    action_type: str
    action_payload: dict[str, Any]
    action_requested_by: str
    action_requested_at: datetime
    required_approvals: int
    status: ApprovalStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    source_approval_no: str | None = None


@dataclass(frozen=True)
class ApprovalDecisionDraft:
    approval_no: str
    decision_type: ApprovalDecisionType
    actor: str
    occurred_at: datetime
    comment: str | None = None
    reason_code: str | None = None
    source_request_no: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApprovalDecision:
    id: str
    approval_no: str
    decision_type: ApprovalDecisionType
    actor: str
    occurred_at: datetime
    comment: str | None
    reason_code: str | None
    source_request_no: str | None
    metadata: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class ApprovalContextEvent:
    event_type: str
    occurred_at: datetime
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ApprovalRequestDetail:
    request: ApprovalRequest
    decisions: tuple[ApprovalDecision, ...]
    previous_request: ApprovalRequest | None = None
    invalidation_reason: str | None = None
    invalidation_sources: tuple[str, ...] = ()
    resolution_required: bool = False
    remaining_scope: dict[str, Any] | None = None


@dataclass(frozen=True)
class ApprovalGateResult:
    allowed: bool
    risk_level: RiskLevel
    approval_required: bool
    approval_request: ApprovalRequest | None
    blocking_reason: str | None
    audit_ref: str | None = None
    fallback_used: bool = False
