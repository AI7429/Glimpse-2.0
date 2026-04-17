from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.control.models import GovernanceCapability
from src.domain.workbench import WorkbenchRole, WorkbenchService, WorkbenchViewKey
from src.domain.workbench.models import WorkbenchUserRoleAssignment


class InMemoryWorkbenchRepository:
    def __init__(self) -> None:
        self.assignments: dict[str, WorkbenchUserRoleAssignment] = {}

    def assign_role(self, *, user_id, role, assigned_by, assigned_at=None):
        assignment = WorkbenchUserRoleAssignment(
            user_id=user_id,
            role=role if isinstance(role, WorkbenchRole) else WorkbenchRole(role),
            assigned_by=assigned_by,
            assigned_at=assigned_at or _at(1),
        )
        self.assignments[user_id] = assignment
        return assignment

    def get_role_assignment(self, user_id: str) -> WorkbenchUserRoleAssignment:
        if user_id not in self.assignments:
            raise LookupError(user_id)
        return self.assignments[user_id]

    def list_role_assignments(self):
        return list(self.assignments.values())


class WorkbenchServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = InMemoryWorkbenchRepository()
        self.service = WorkbenchService(self.repository)

    def test_navigation_returns_all_core_views_with_route_skeletons(self) -> None:
        self.service.assign_role(user_id="observer-1", role=WorkbenchRole.OBSERVER, assigned_by="system")

        navigation = self.service.list_navigation_for_user("observer-1")

        self.assertEqual(len(navigation), 8)
        self.assertTrue(any(item.item.view_key == WorkbenchViewKey.EXPERIMENT for item in navigation))
        self.assertTrue(all(access.item.list_route.startswith("/workbench/") for access in navigation))
        self.assertTrue(all("view-list" in access.available_actions for access in navigation))
        self.assertTrue(all("view-detail" in access.available_actions for access in navigation))

    def test_operator_cannot_execute_governance_capability(self) -> None:
        self.service.assign_role(user_id="operator-1", role=WorkbenchRole.OPERATOR, assigned_by="system")

        allowed = self.service.can_execute_governance_capability(
            "operator-1",
            GovernanceCapability.APPROVE,
        )

        self.assertFalse(allowed)

    def test_governance_roles_must_be_separated(self) -> None:
        self.service.assign_role(user_id="init-1", role=WorkbenchRole.GOVERNANCE_INITIATOR, assigned_by="system")
        self.service.assign_role(user_id="approve-1", role=WorkbenchRole.GOVERNANCE_APPROVER, assigned_by="system")
        self.service.assign_role(user_id="confirm-1", role=WorkbenchRole.GOVERNANCE_CONFIRMER, assigned_by="system")

        allowed = self.service.validate_governance_path(
            initiator_user_id="init-1",
            approver_user_id="approve-1",
            confirmer_user_id="confirm-1",
        )
        rejected = self.service.validate_governance_path(
            initiator_user_id="init-1",
            approver_user_id="init-1",
            confirmer_user_id="confirm-1",
        )

        self.assertTrue(allowed.allowed)
        self.assertFalse(rejected.allowed)
        self.assertEqual(rejected.blocking_reason, "workbench-governance-approve-capability-required")


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()