from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from src.domain.control.models import GovernanceCapability
from src.domain.workbench.models import (
    GovernancePathCheck,
    WorkbenchNavigationItem,
    WorkbenchRole,
    WorkbenchRoleProfile,
    WorkbenchUserRoleAssignment,
    WorkbenchViewAccess,
    WorkbenchViewKey,
)


class WorkbenchRepository(Protocol):
    def assign_role(
        self,
        *,
        user_id: str,
        role: WorkbenchRole | str,
        assigned_by: str,
        assigned_at: datetime | None = None,
    ) -> WorkbenchUserRoleAssignment:
        ...

    def get_role_assignment(self, user_id: str) -> WorkbenchUserRoleAssignment:
        ...

    def list_role_assignments(self) -> list[WorkbenchUserRoleAssignment]:
        ...


class WorkbenchService:
    _NAVIGATION = (
        WorkbenchNavigationItem(WorkbenchViewKey.MARKET_LEDGER, "市场观察台", "/workbench/market-ledger", "/workbench/market-ledger/{id}", "ledger-entry"),
        WorkbenchNavigationItem(WorkbenchViewKey.CEU, "CEU 工作台", "/workbench/ceus", "/workbench/ceus/{ceu_no}", "ceu"),
        WorkbenchNavigationItem(WorkbenchViewKey.STRATEGY, "Strategy Card 工作台", "/workbench/strategies", "/workbench/strategies/{card_no}", "strategy-card"),
        WorkbenchNavigationItem(WorkbenchViewKey.EXPERIMENT, "Experiment 工作台", "/workbench/experiments", "/workbench/experiments/{experiment_no}", "experiment"),
        WorkbenchNavigationItem(WorkbenchViewKey.STATE_SNAPSHOT, "State Snapshot 工作台", "/workbench/snapshots", "/workbench/snapshots/{snapshot_no}", "state-snapshot"),
        WorkbenchNavigationItem(WorkbenchViewKey.CRITIC_REPLAY, "Critic 回放中心", "/workbench/replay", "/workbench/replay/{subject_type}/{subject_id}", "replay"),
        WorkbenchNavigationItem(WorkbenchViewKey.APPROVAL_CONTROL, "审批与熔断中心", "/workbench/governance", "/workbench/governance/{subject_type}/{subject_id}", "governance"),
        WorkbenchNavigationItem(WorkbenchViewKey.ARCHIVE_STAGE, "档案与阶段中心", "/workbench/archive", "/workbench/archive/{record_no}", "archive"),
    )

    _ROLE_PROFILES = {
        WorkbenchRole.OBSERVER: WorkbenchRoleProfile(
            role=WorkbenchRole.OBSERVER,
            label="只读观察者",
            governance_capabilities=(),
            can_operate=False,
        ),
        WorkbenchRole.OPERATOR: WorkbenchRoleProfile(
            role=WorkbenchRole.OPERATOR,
            label="运营者",
            governance_capabilities=(),
            can_operate=True,
        ),
        WorkbenchRole.GOVERNANCE_INITIATOR: WorkbenchRoleProfile(
            role=WorkbenchRole.GOVERNANCE_INITIATOR,
            label="治理发起者",
            governance_capabilities=(GovernanceCapability.INITIATE,),
            can_operate=False,
        ),
        WorkbenchRole.GOVERNANCE_APPROVER: WorkbenchRoleProfile(
            role=WorkbenchRole.GOVERNANCE_APPROVER,
            label="治理审批者",
            governance_capabilities=(GovernanceCapability.APPROVE,),
            can_operate=False,
        ),
        WorkbenchRole.GOVERNANCE_CONFIRMER: WorkbenchRoleProfile(
            role=WorkbenchRole.GOVERNANCE_CONFIRMER,
            label="治理确认者",
            governance_capabilities=(GovernanceCapability.CONFIRM,),
            can_operate=False,
        ),
    }

    def __init__(self, repository: WorkbenchRepository) -> None:
        self.repository = repository

    def assign_role(
        self,
        *,
        user_id: str,
        role: WorkbenchRole | str,
        assigned_by: str,
        assigned_at: datetime | None = None,
    ) -> WorkbenchUserRoleAssignment:
        return self.repository.assign_role(
            user_id=_required_text(user_id, "user_id"),
            role=_role(role),
            assigned_by=_required_text(assigned_by, "assigned_by"),
            assigned_at=assigned_at or _utc_now(),
        )

    def get_role_permission_matrix(self) -> tuple[WorkbenchRoleProfile, ...]:
        return tuple(self._ROLE_PROFILES.values())

    def get_view_access(self, user_id: str, view_key: WorkbenchViewKey | str) -> WorkbenchViewAccess:
        target = _view_key(view_key)
        for access in self.list_navigation_for_user(user_id):
            if access.item.view_key == target:
                return access
        raise LookupError(f"workbench view not found: {target.value}")

    def list_navigation_for_user(self, user_id: str) -> tuple[WorkbenchViewAccess, ...]:
        assignment = self.repository.get_role_assignment(_required_text(user_id, "user_id"))
        profile = self._ROLE_PROFILES[assignment.role]
        accesses = []
        for item in self._NAVIGATION:
            actions = ["view-list", "view-detail"]
            if profile.can_operate and item.view_key in {
                WorkbenchViewKey.MARKET_LEDGER,
                WorkbenchViewKey.CEU,
                WorkbenchViewKey.STRATEGY,
                WorkbenchViewKey.EXPERIMENT,
                WorkbenchViewKey.STATE_SNAPSHOT,
            }:
                actions.append("operate")
            if item.view_key == WorkbenchViewKey.APPROVAL_CONTROL:
                actions.extend(capability.value for capability in profile.governance_capabilities)
            accesses.append(
                WorkbenchViewAccess(
                    item=item,
                    role=assignment.role,
                    available_actions=tuple(actions),
                    governance_capabilities=profile.governance_capabilities,
                )
            )
        return tuple(accesses)

    def can_access_view(self, user_id: str, view_key: WorkbenchViewKey | str) -> bool:
        try:
            self.get_view_access(user_id, view_key)
            return True
        except LookupError:
            return False

    def can_operate_view(self, user_id: str, view_key: WorkbenchViewKey | str) -> bool:
        try:
            return "operate" in self.get_view_access(user_id, view_key).available_actions
        except LookupError:
            return False

    def can_execute_governance_capability(
        self,
        user_id: str,
        capability: GovernanceCapability | str,
    ) -> bool:
        assignment = self.repository.get_role_assignment(_required_text(user_id, "user_id"))
        return _capability(capability) in self._ROLE_PROFILES[assignment.role].governance_capabilities

    def validate_governance_path(
        self,
        *,
        initiator_user_id: str,
        approver_user_id: str | None = None,
        confirmer_user_id: str | None = None,
    ) -> GovernancePathCheck:
        initiator = self.repository.get_role_assignment(_required_text(initiator_user_id, "initiator_user_id"))
        if initiator.role != WorkbenchRole.GOVERNANCE_INITIATOR:
            return GovernancePathCheck(False, "workbench-governance-initiate-capability-required", (WorkbenchRole.GOVERNANCE_INITIATOR,))
        if approver_user_id is not None:
            approver = self.repository.get_role_assignment(_required_text(approver_user_id, "approver_user_id"))
            if approver.role != WorkbenchRole.GOVERNANCE_APPROVER:
                return GovernancePathCheck(False, "workbench-governance-approve-capability-required", (WorkbenchRole.GOVERNANCE_APPROVER,))
            if approver.user_id == initiator.user_id:
                return GovernancePathCheck(False, "workbench-governance-roles-must-be-separated", (WorkbenchRole.GOVERNANCE_INITIATOR, WorkbenchRole.GOVERNANCE_APPROVER))
        if confirmer_user_id is not None:
            confirmer = self.repository.get_role_assignment(_required_text(confirmer_user_id, "confirmer_user_id"))
            if confirmer.role != WorkbenchRole.GOVERNANCE_CONFIRMER:
                return GovernancePathCheck(False, "workbench-governance-confirm-capability-required", (WorkbenchRole.GOVERNANCE_CONFIRMER,))
            if confirmer.user_id == initiator.user_id or confirmer_user_id == approver_user_id:
                return GovernancePathCheck(False, "workbench-governance-roles-must-be-separated", (WorkbenchRole.GOVERNANCE_INITIATOR, WorkbenchRole.GOVERNANCE_APPROVER, WorkbenchRole.GOVERNANCE_CONFIRMER))
        return GovernancePathCheck(True, None, ())


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _role(value: WorkbenchRole | str) -> WorkbenchRole:
    if isinstance(value, WorkbenchRole):
        return value
    return WorkbenchRole(_required_text(str(value), "role"))


def _view_key(value: WorkbenchViewKey | str) -> WorkbenchViewKey:
    if isinstance(value, WorkbenchViewKey):
        return value
    return WorkbenchViewKey(_required_text(str(value), "view_key"))


def _capability(value: GovernanceCapability | str) -> GovernanceCapability:
    if isinstance(value, GovernanceCapability):
        return value
    return GovernanceCapability(_required_text(str(value), "capability"))