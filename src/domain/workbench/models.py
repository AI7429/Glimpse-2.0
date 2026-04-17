from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from src.domain.control.models import GovernanceCapability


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