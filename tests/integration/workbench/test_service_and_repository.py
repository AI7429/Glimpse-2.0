from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.domain.control.models import GovernanceCapability
from src.domain.workbench import WorkbenchRole, WorkbenchService, WorkbenchViewKey
from src.infrastructure.persistence.workbench.repository import WorkbenchRepository


class WorkbenchServiceAndRepositoryIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = WorkbenchRepository(self.connection)
        self.repository.initialize_schema()
        self.service = WorkbenchService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_role_assignment_and_navigation_access(self) -> None:
        self.service.assign_role(user_id="observer-1", role=WorkbenchRole.OBSERVER, assigned_by="system")
        self.service.assign_role(user_id="operator-1", role=WorkbenchRole.OPERATOR, assigned_by="system")

        observer_navigation = self.service.list_navigation_for_user("observer-1")
        operator_navigation = self.service.list_navigation_for_user("operator-1")

        self.assertTrue(self.service.can_access_view("observer-1", WorkbenchViewKey.CEU))
        self.assertTrue(any(access.item.view_key == WorkbenchViewKey.APPROVAL_CONTROL for access in observer_navigation))
        strategy_access = next(access for access in operator_navigation if access.item.view_key == WorkbenchViewKey.STRATEGY)
        self.assertIn("operate", strategy_access.available_actions)

    def test_governance_capabilities_are_role_scoped(self) -> None:
        self.service.assign_role(user_id="init-1", role=WorkbenchRole.GOVERNANCE_INITIATOR, assigned_by="system")
        self.service.assign_role(user_id="approve-1", role=WorkbenchRole.GOVERNANCE_APPROVER, assigned_by="system")
        self.service.assign_role(user_id="confirm-1", role=WorkbenchRole.GOVERNANCE_CONFIRMER, assigned_by="system")

        self.assertTrue(self.service.can_execute_governance_capability("init-1", GovernanceCapability.INITIATE))
        self.assertFalse(self.service.can_execute_governance_capability("init-1", GovernanceCapability.APPROVE))
        self.assertTrue(self.service.can_execute_governance_capability("approve-1", GovernanceCapability.APPROVE))
        self.assertTrue(self.service.can_execute_governance_capability("confirm-1", GovernanceCapability.CONFIRM))


if __name__ == "__main__":
    unittest.main()