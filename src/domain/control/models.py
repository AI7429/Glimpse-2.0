from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class ProtectionLevel(str, Enum):
    HARD = "hard"
    GOVERNED = "governed"


class ProtectedActionBlockMode(str, Enum):
    FORBID = "forbid"
    GOVERNANCE_REVIEW = "governance-review"


class ProtectedActionRuleStatus(str, Enum):
    ACTIVE = "active"
    DISABLED = "disabled"


class GovernanceCapability(str, Enum):
    INITIATE = "governance_initiate"
    APPROVE = "governance_approve"
    CONFIRM = "governance_confirm"


class CircuitBreakerScope(str, Enum):
    SKILL = "skill"
    STRATEGY = "strategy"
    RESOURCE = "resource"
    SYSTEM = "system"


class CircuitBreakerSeverity(str, Enum):
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CircuitBreakerRollbackLevel(str, Enum):
    SKILL = "skill"
    STRATEGY = "strategy"
    RESOURCE = "resource"
    SYSTEM = "system"


class CircuitBreakerResolutionStatus(str, Enum):
    ACTIVE = "active"
    RESOLVED = "resolved"


class ProtectedActionAuditEvent(str, Enum):
    BLOCKED = "blocked"
    CAPABILITY_DENIED = "capability-denied"
    REVIEW_REQUIRED = "review-required"
    CONFIRMATION_REQUIRED = "confirmation-required"
    CONFIRMATION_REJECTED = "confirmation-rejected"
    AUTHORIZED = "authorized"
    CONFIRMED = "confirmed"


@dataclass(frozen=True)
class ProtectedActionRequest:
    action_type: str
    action_payload: dict[str, Any] = field(default_factory=dict)
    subject_type: str = "system"
    subject_id: str = "system"
    requested_by: str = "system"
    requested_at: datetime | None = None
    reason: str = ""


@dataclass(frozen=True)
class CircuitBreakerEvaluationSnapshot:
    subject_type: str = "system"
    subject_id: str = "system"
    observed_at: datetime | None = None
    major_risk_event_count: int | None = None
    consecutive_failed_experiments: int | None = None
    net_profit_series: tuple[float, ...] = ()
    manual_hours_spent: float | None = None
    manual_hours_budget: float | None = None
    evidence_complete: bool = True
    missing_sources: tuple[str, ...] = ()
    blocked_scope: CircuitBreakerScope | str | None = None


@dataclass(frozen=True)
class CircuitBreakerTrigger:
    rule_code: str
    trigger_source: str
    trigger_reason: str
    severity: CircuitBreakerSeverity
    blocked_scope: CircuitBreakerScope
    rollback_level: CircuitBreakerRollbackLevel
    recovery_requirements: tuple[str, ...] = ()
    decision_basis: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CircuitBreakerAssessment:
    hit_rules: tuple[CircuitBreakerTrigger, ...]
    selected_trigger: CircuitBreakerTrigger | None


@dataclass(frozen=True)
class CircuitBreakerRecordDraft:
    subject_type: str
    subject_id: str
    trigger_source: str
    trigger_reason: str
    severity: CircuitBreakerSeverity
    blocked_scope: CircuitBreakerScope
    rollback_level: CircuitBreakerRollbackLevel
    recovery_requirements: tuple[str, ...] = ()
    hit_rule_codes: tuple[str, ...] = ()
    decision_basis: dict[str, Any] = field(default_factory=dict)
    resolution_status: CircuitBreakerResolutionStatus = CircuitBreakerResolutionStatus.ACTIVE
    triggered_at: datetime | None = None
    resolved_at: datetime | None = None


@dataclass(frozen=True)
class CircuitBreakerRecord:
    id: str
    breaker_no: str
    subject_type: str
    subject_id: str
    trigger_source: str
    trigger_reason: str
    severity: CircuitBreakerSeverity
    blocked_scope: CircuitBreakerScope
    rollback_level: CircuitBreakerRollbackLevel
    recovery_requirements: tuple[str, ...]
    hit_rule_codes: tuple[str, ...]
    decision_basis: dict[str, Any]
    resolution_status: CircuitBreakerResolutionStatus
    triggered_at: datetime
    resolved_at: datetime | None = None


@dataclass(frozen=True)
class CircuitBreakerExecutionRequest:
    action_type: str
    subject_type: str = "system"
    subject_id: str = "system"
    requested_by: str = "system"
    requested_at: datetime | None = None
    action_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CircuitBreakerGateResult:
    allowed: bool
    blocking_reason: str | None
    breaker_ref: str | None = None
    blocked_scope: CircuitBreakerScope | None = None
    severity: CircuitBreakerSeverity | None = None
    rollback_level: CircuitBreakerRollbackLevel | None = None
    recovery_requirements: tuple[str, ...] = ()
    decision_basis: dict[str, Any] = field(default_factory=dict)
    record: CircuitBreakerRecord | None = None


@dataclass(frozen=True)
class ProtectedActionRule:
    id: str
    action_type: str
    protection_level: ProtectionLevel
    block_mode: ProtectedActionBlockMode
    extra_approval_required: bool
    double_confirm_required: bool
    status: ProtectedActionRuleStatus
    updated_reason: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ProtectedActionAuditDraft:
    action_type: str
    subject_type: str
    subject_id: str
    actor: str
    event_type: ProtectedActionAuditEvent
    reason: str
    protection_level: ProtectionLevel
    action_payload: dict[str, Any] = field(default_factory=dict)
    block_mode: ProtectedActionBlockMode | None = None
    approval_no: str | None = None
    confirmer: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProtectedActionAudit:
    id: str
    audit_no: str
    action_type: str
    subject_type: str
    subject_id: str
    actor: str
    confirmer: str | None
    event_type: ProtectedActionAuditEvent
    reason: str
    protection_level: ProtectionLevel
    block_mode: ProtectedActionBlockMode | None
    approval_no: str | None
    action_payload: dict[str, Any]
    metadata: dict[str, Any]
    created_at: datetime


@dataclass(frozen=True)
class ProtectedActionDetail:
    rule: ProtectedActionRule | None
    audits: tuple[ProtectedActionAudit, ...]


@dataclass(frozen=True)
class ProtectedActionCheckResult:
    allowed: bool
    blocking_reason: str | None
    required_capabilities: tuple[GovernanceCapability, ...] = ()
    double_confirm_required: bool = False
    protection_level: ProtectionLevel | None = None
    block_mode: ProtectedActionBlockMode | None = None
    audit_ref: str | None = None
    approval_ref: str | None = None
    rule: ProtectedActionRule | None = None
