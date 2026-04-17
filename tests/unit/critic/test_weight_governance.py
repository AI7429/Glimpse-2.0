from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from src.domain.approval.models import ApprovalAction, ApprovalGateResult, ApprovalRequest, ApprovalStatus, RiskLevel
from src.domain.critic import (
    CriticWeightChangeDraft,
    CriticWeightGovernanceService,
    CriticWeightVersion,
    CriticWeightVersionStatus,
)


class InMemoryCriticRepository:
    def __init__(self) -> None:
        self.weight_versions = [
            CriticWeightVersion(
                id="weight-id-1",
                version_no="WGT-0001",
                effective_month="2026-04",
                weight_payload=_payload(0.2, 0.2, 0.2, 0.2, 0.2),
                change_reason="default",
                expected_impact="baseline",
                review_due_at=_at(30),
                is_current=True,
                status=CriticWeightVersionStatus.ACTIVE,
            )
        ]

    def get_current_weight_version(self) -> CriticWeightVersion:
        for version in self.weight_versions:
            if version.is_current:
                return version
        raise LookupError("current weight version not found")

    def create_weight_version(self, draft: CriticWeightVersion) -> CriticWeightVersion:
        version = replace(
            draft,
            id=f"weight-id-{len(self.weight_versions) + 1}",
            version_no=f"WGT-{len(self.weight_versions) + 1:04d}",
        )
        self.weight_versions.append(version)
        return version

    def get_weight_version_by_no(self, version_no: str) -> CriticWeightVersion:
        for version in self.weight_versions:
            if version.version_no == version_no:
                return version
        raise LookupError(version_no)

    def list_weight_versions(self) -> list[CriticWeightVersion]:
        return list(self.weight_versions)

    def update_weight_version_approval_request_ref(
        self,
        version_no: str,
        approval_request_ref: str,
    ) -> CriticWeightVersion:
        version = self.get_weight_version_by_no(version_no)
        updated = replace(version, approval_request_ref=approval_request_ref)
        self.weight_versions = [
            updated if item.version_no == version_no else item for item in self.weight_versions
        ]
        return updated

    def activate_weight_version(self, version_no: str) -> CriticWeightVersion:
        updated_versions: list[CriticWeightVersion] = []
        activated: CriticWeightVersion | None = None
        for version in self.weight_versions:
            if version.version_no == version_no:
                activated = replace(
                    version,
                    is_current=True,
                    status=CriticWeightVersionStatus.ACTIVE,
                )
                updated_versions.append(activated)
            elif version.is_current:
                updated_versions.append(
                    replace(version, is_current=False, status=CriticWeightVersionStatus.SUPERSEDED)
                )
            else:
                updated_versions.append(version)
        self.weight_versions = updated_versions
        if activated is None:
            raise LookupError(version_no)
        return activated

    def get_previous_published_weight_version(self, version_no: str) -> CriticWeightVersion | None:
        published = [
            version
            for version in self.weight_versions
            if version.version_no != version_no
            and version.status != CriticWeightVersionStatus.PENDING_APPROVAL
        ]
        return published[-1] if published else None


class FakeApprovalService:
    def __init__(self) -> None:
        self.counter = 0
        self.requests: dict[str, ApprovalRequest] = {}

    def evaluate_action(self, action: ApprovalAction, *, request_type: str = "execution-gate", context_events=()):
        self.counter += 1
        approval_no = f"APR-{self.counter:04d}"
        self.requests[approval_no] = ApprovalRequest(
            id=f"approval-id-{self.counter}",
            approval_no=approval_no,
            request_type=request_type,
            risk_level=RiskLevel.HIGH,
            subject_type=action.subject_type,
            subject_id=action.subject_id,
            action_type=action.action_type,
            action_payload=dict(action.action_payload),
            action_requested_by=action.requested_by,
            action_requested_at=action.requested_at or _at(1),
            required_approvals=1,
            status=ApprovalStatus.PENDING,
            created_by=action.requested_by,
            created_at=action.requested_at or _at(1),
            updated_at=action.requested_at or _at(1),
        )
        return ApprovalGateResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            approval_required=True,
            approval_request=self.requests[approval_no],
            blocking_reason="approval-required:high-risk",
            audit_ref=approval_no,
            fallback_used=True,
        )


class FakeApprovalRepository:
    def __init__(self, approval_service: FakeApprovalService) -> None:
        self.approval_service = approval_service

    def get_by_approval_no(self, approval_no: str) -> ApprovalRequest:
        return self.approval_service.requests[approval_no]


class CriticWeightGovernanceServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = InMemoryCriticRepository()
        self.approval_service = FakeApprovalService()
        self.approval_repository = FakeApprovalRepository(self.approval_service)
        self.service = CriticWeightGovernanceService(
            self.repository,
            approval_service=self.approval_service,
            approval_repository=self.approval_repository,
        )

    def test_invalid_weight_payload_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "critic-weight-payload-total-invalid"):
            self.service.propose_weight_change(
                CriticWeightChangeDraft(
                    effective_month="2026-05",
                    weight_payload=_payload(0.3, 0.2, 0.2, 0.2, 0.2),
                    change_reason="rebalance",
                    expected_impact="more conservative",
                    review_due_at=_at(40),
                    requested_by="governor-1",
                )
            )

    def test_same_month_change_is_blocked_by_freeze(self) -> None:
        with self.assertRaisesRegex(ValueError, "critic-weight-month-frozen"):
            self.service.propose_weight_change(
                CriticWeightChangeDraft(
                    effective_month="2026-04",
                    weight_payload=_payload(0.15, 0.25, 0.2, 0.2, 0.2),
                    change_reason="rebalance",
                    expected_impact="more growth bias",
                    review_due_at=_at(40),
                    requested_by="governor-1",
                )
            )

    def test_proposal_stays_pending_until_approved_and_activated(self) -> None:
        proposal = self.service.propose_weight_change(
            CriticWeightChangeDraft(
                effective_month="2026-05",
                weight_payload=_payload(0.15, 0.2, 0.2, 0.25, 0.2),
                change_reason="risk-heavy month",
                expected_impact="reduce premature promote decisions",
                review_due_at=_at(40),
                affected_subject_refs=("experiment",),
                requested_by="governor-1",
            )
        )

        self.assertEqual(proposal.version.status, CriticWeightVersionStatus.PENDING_APPROVAL)
        self.assertEqual(self.repository.get_current_weight_version().version_no, "WGT-0001")
        self.assertEqual(proposal.approval_request_ref, "APR-0001")

        pending_request = self.approval_service.requests[proposal.approval_request_ref]
        self.approval_service.requests[proposal.approval_request_ref] = replace(
            pending_request,
            status=ApprovalStatus.APPROVED,
        )

        activated = self.service.activate_weight_version(proposal.version.version_no)

        self.assertEqual(activated.version_no, proposal.version.version_no)
        self.assertEqual(activated.status, CriticWeightVersionStatus.ACTIVE)
        self.assertEqual(self.repository.get_weight_version_by_no("WGT-0001").status, CriticWeightVersionStatus.SUPERSEDED)


def _payload(revenue: float, asset: float, transferability: float, risk: float, human: float) -> dict[str, float]:
    return {
        "revenue_contribution": revenue,
        "asset_compounding": asset,
        "transferability": transferability,
        "risk_loss": risk,
        "human_effort": human,
    }


def _at(day: int) -> datetime:
    return datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc) + timedelta(days=day - 1)


if __name__ == "__main__":
    unittest.main()