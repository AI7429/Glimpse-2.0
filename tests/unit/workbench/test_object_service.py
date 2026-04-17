from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timezone

from src.domain.approval.models import RiskLevel
from src.domain.ceu.models import (
    CEUAssociationCompleteness,
    CEUDetail,
    CEUGovernanceSnapshot,
    CEURecord,
    CEUStrategyAssociation,
    CEUStatus,
)
from src.domain.experiment.models import ExperimentDetail, ExperimentRecord, ExperimentStatus
from src.domain.ledger.models import LedgerEntry, LedgerEntryDetail
from src.domain.strategy.models import StrategyCardRecord, StrategyCardStatus
from src.domain.workbench import (
    WorkbenchConcurrencyConflictError,
    WorkbenchObjectViewService,
    WorkbenchRelatedRef,
    WorkbenchRole,
    WorkbenchService,
    WorkbenchUserRoleAssignment,
    WorkbenchViewKey,
)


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


class InMemoryAuditRepository:
    def __init__(self) -> None:
        self.items = []

    def create_object_change_audit(self, **kwargs):
        self.items.append(kwargs)
        return kwargs

    def list_object_change_audits(self, *, view_key, record_ref):
        return [item for item in self.items if item["view_key"] == view_key and item["record_ref"] == record_ref]


class FakeLedgerRepository:
    def __init__(self) -> None:
        self.entries = {
            "LED-000001": LedgerEntry(
                id="ledger-1",
                entry_no="LED-000001",
                ledger_type="operating",
                occurred_at=_at(1),
                source_type="manual",
                source_id="CEU-0001",
                created_by="operator-1",
                payload={"amount": 100.0},
                source_metadata={"original_source_summary": "initial operating cost"},
                duplicate_status="normal",
                include_in_aggregation=True,
                duplicate_group_id=None,
                duplicate_note=None,
                duplicate_signature=None,
                idempotency_key=None,
                created_at=_at(1),
            )
        }

    def list_all(self):
        return list(self.entries.values())

    def get_entry_detail(self, entry_no: str):
        entry = self.entries[entry_no]
        return LedgerEntryDetail(
            entry_no=entry.entry_no,
            ledger_type=entry.ledger_type,
            source_type=entry.source_type,
            source_id=entry.source_id,
            created_by=entry.created_by,
            occurred_at=entry.occurred_at,
            recorded_at=entry.created_at,
            adapter_id=None,
            source_event_id=None,
            source_batch_id=None,
            original_source_summary=entry.source_metadata.get("original_source_summary"),
            duplicate_status=entry.duplicate_status,
            include_in_aggregation=entry.include_in_aggregation,
            duplicate_group_id=entry.duplicate_group_id,
            duplicate_note=entry.duplicate_note,
        )


class FakeAssociationRepository:
    def __init__(self) -> None:
        self.by_ceu = {
            "CEU-0001": [
                CEUStrategyAssociation(
                    ceu_no="CEU-0001",
                    strategy_card_no="STR-0001",
                    associated_by="operator-1",
                    associated_at=_at(1),
                    association_reason="linked",
                )
            ]
        }

    def list_by_ceu(self, ceu_no: str):
        return list(self.by_ceu.get(ceu_no, []))

    def list_by_strategy_card(self, strategy_card_no: str):
        items = []
        for associations in self.by_ceu.values():
            for item in associations:
                if item.strategy_card_no == strategy_card_no:
                    items.append(item)
        return items


class FakeCEUService:
    def __init__(self) -> None:
        self.records = {
            "CEU-0001": CEURecord(
                id="ceu-1",
                ceu_no="CEU-0001",
                hypothesis="test ceu",
                parent_asset_ref="asset-1",
                target_frontstage="douyin",
                platform_variants=({"platform": "douyin", "variant_ref": "variant-1"},),
                relationship_summary={"strategy_card_refs": ["STR-0001"]},
                owner="owner-1",
                created_by="operator-1",
                status=CEUStatus.ACTIVE,
                governance=CEUGovernanceSnapshot(),
                created_at=_at(1),
                updated_at=_at(1),
                last_status_change_at=_at(1),
                last_status_change_reason="created",
                last_status_changed_by="operator-1",
            )
        }

    def list_all(self):
        return list(self.records.values())

    def get_detail(self, ceu_no: str):
        record = self.records[ceu_no]
        return CEUDetail(
            ceu=record,
            performance_summary={"net_profit": 88.0},
            risk_summary={"level": "low"},
            labor_summary={"hours": 2},
            association_completeness=CEUAssociationCompleteness(has_valid_association=True),
        )

    def create(self, **kwargs):
        record = replace(
            next(iter(self.records.values())),
            ceu_no="CEU-0002",
            id="ceu-2",
            hypothesis=kwargs["hypothesis"],
            parent_asset_ref=kwargs["parent_asset_ref"],
            target_frontstage=kwargs["target_frontstage"],
            platform_variants=tuple(kwargs["platform_variants"]),
            relationship_summary=kwargs["relationship_summary"],
            owner=kwargs["owner"],
            created_by=kwargs["created_by"],
            created_at=_at(2),
            updated_at=_at(2),
        )
        self.records[record.ceu_no] = record
        return record

    def update(self, ceu_no: str, **kwargs):
        current = self.records[ceu_no]
        updated = replace(
            current,
            hypothesis=kwargs.get("hypothesis") or current.hypothesis,
            updated_at=_at(3),
        )
        self.records[ceu_no] = updated
        return updated


class FakeStrategyService:
    def __init__(self) -> None:
        self.records = {
            "STR-0001": StrategyCardRecord(
                id="strategy-1",
                card_no="STR-0001",
                track="growth",
                platforms=("douyin",),
                frontstage_roles=("host",),
                content_format="short-video",
                revenue_path="ads",
                known_risks=("copyright",),
                latest_result_evidence=None,
                status=StrategyCardStatus.OBSERVE,
                created_by="operator-1",
                created_at=_at(1),
                updated_at=_at(1),
                last_transition_at=_at(1),
                last_transition_reason="created",
                last_transition_basis=None,
                last_transition_by="operator-1",
            ),
            "STR-0002": StrategyCardRecord(
                id="strategy-2",
                card_no="STR-0002",
                track="retention",
                platforms=("xhs",),
                frontstage_roles=("editor",),
                content_format="image-post",
                revenue_path="ads",
                known_risks=("fatigue",),
                latest_result_evidence=None,
                status=StrategyCardStatus.OBSERVE,
                created_by="operator-1",
                created_at=_at(1),
                updated_at=_at(1),
                last_transition_at=_at(1),
                last_transition_reason="created",
                last_transition_basis=None,
                last_transition_by="operator-1",
            )
        }

    def list_all(self):
        return list(self.records.values())

    def get_detail(self, card_no: str):
        if card_no not in self.records:
            raise LookupError(card_no)
        return self.records[card_no]

    def list_history(self, card_no: str):
        return []

    def create(self, **kwargs):
        record = replace(
            next(iter(self.records.values())),
            card_no="STR-0002",
            id="strategy-2",
            track=kwargs["track"],
            platforms=tuple(kwargs["platforms"]),
            frontstage_roles=tuple(kwargs["frontstage_roles"]),
            content_format=kwargs["content_format"],
            revenue_path=kwargs["revenue_path"],
            known_risks=tuple(kwargs["known_risks"]),
            created_by=kwargs["created_by"],
            created_at=_at(2),
            updated_at=_at(2),
        )
        self.records[record.card_no] = record
        return record

    def update(self, card_no: str, **kwargs):
        current = self.records[card_no]
        updated = replace(current, track=kwargs.get("track") or current.track, updated_at=_at(3))
        self.records[card_no] = updated
        return updated


class FakeExperimentService:
    def __init__(self) -> None:
        self.records = {
            "EXP-0001": ExperimentRecord(
                id="exp-1",
                experiment_no="EXP-0001",
                hypothesis="test experiment",
                ceu_ref="CEU-0001",
                strategy_card_ref="STR-0001",
                window_start=_at(1),
                window_end=_at(2),
                budget_limit=100.0,
                success_criteria=("ctr up",),
                failure_criteria=("ctr down",),
                risk_level=RiskLevel.LOW,
                approval_required=False,
                execution_result=None,
                critic_conclusion=None,
                data_insufficient=False,
                status=ExperimentStatus.DRAFT,
                created_by="operator-1",
                created_at=_at(1),
                updated_at=_at(1),
                last_transition_at=_at(1),
                last_transition_reason="created",
                last_transition_by="operator-1",
            )
        }

    def list_all(self):
        return list(self.records.values())

    def get_detail(self, experiment_no: str):
        record = self.records[experiment_no]
        return ExperimentDetail(experiment=record, history=(), result_summary=None)

    def create(self, **kwargs):
        record = replace(
            next(iter(self.records.values())),
            experiment_no="EXP-0002",
            id="exp-2",
            hypothesis=kwargs["hypothesis"],
            ceu_ref=kwargs["ceu_ref"],
            strategy_card_ref=kwargs["strategy_card_ref"],
            window_start=kwargs["window_start"],
            window_end=kwargs["window_end"],
            budget_limit=kwargs["budget_limit"],
            success_criteria=tuple(kwargs["success_criteria"]),
            failure_criteria=tuple(kwargs["failure_criteria"]),
            risk_level=kwargs["risk_level"],
            approval_required=kwargs["approval_required"],
            created_by=kwargs["created_by"],
            created_at=_at(2),
            updated_at=_at(2),
        )
        self.records[record.experiment_no] = record
        return record

    def update(self, experiment_no: str, **kwargs):
        current = self.records[experiment_no]
        updated = replace(current, hypothesis=kwargs.get("hypothesis") or current.hypothesis, updated_at=_at(3))
        self.records[experiment_no] = updated
        return updated


class WorkbenchObjectViewServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workbench_repository = InMemoryWorkbenchRepository()
        self.audit_repository = InMemoryAuditRepository()
        self.workbench_service = WorkbenchService(self.workbench_repository)
        self.object_service = WorkbenchObjectViewService(
            workbench_service=self.workbench_service,
            audit_repository=self.audit_repository,
            ledger_repository=FakeLedgerRepository(),
            ceu_service=FakeCEUService(),
            strategy_service=FakeStrategyService(),
            experiment_service=FakeExperimentService(),
            association_repository=FakeAssociationRepository(),
        )
        self.workbench_service.assign_role(user_id="operator-1", role=WorkbenchRole.OPERATOR, assigned_by="system")
        self.workbench_service.assign_role(user_id="observer-1", role=WorkbenchRole.OBSERVER, assigned_by="system")

    def test_list_objects_returns_related_refs_and_available_actions(self) -> None:
        rows = self.object_service.list_objects(user_id="operator-1", view_key=WorkbenchViewKey.CEU)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].record_ref, "CEU-0001")
        self.assertIn("operate", rows[0].available_actions)
        self.assertEqual(rows[0].related_refs, (WorkbenchRelatedRef(WorkbenchViewKey.STRATEGY, "STR-0001", "STR-0001"),))

    def test_update_detects_stale_version_and_records_blocked_audit(self) -> None:
        with self.assertRaises(WorkbenchConcurrencyConflictError) as context:
            self.object_service.update_object(
                user_id="operator-1",
                view_key=WorkbenchViewKey.CEU,
                record_ref="CEU-0001",
                payload={"hypothesis": "new hypothesis"},
                expected_updated_at=_at(2),
                reason="refresh ceu",
            )

        self.assertEqual(context.exception.record_ref, "CEU-0001")
        self.assertEqual(self.audit_repository.items[-1]["blocking_reason"], "workbench-version-conflict")
        self.assertEqual(self.audit_repository.items[-1]["outcome"], "blocked")

    def test_observer_cannot_operate_object_views(self) -> None:
        with self.assertRaises(PermissionError):
            self.object_service.create_object(
                user_id="observer-1",
                view_key=WorkbenchViewKey.STRATEGY,
                payload={
                    "track": "new",
                    "platforms": ["douyin"],
                    "frontstage_roles": ["host"],
                    "content_format": "short-video",
                    "revenue_path": "ads",
                    "known_risks": ["copyright"],
                },
                reason="create strategy",
            )

    def test_experiment_create_requires_existing_ceu_strategy_association(self) -> None:
        with self.assertRaisesRegex(ValueError, "association-required"):
            self.object_service.create_object(
                user_id="operator-1",
                view_key=WorkbenchViewKey.EXPERIMENT,
                payload={
                    "hypothesis": "new exp",
                    "ceu_ref": "CEU-0001",
                    "strategy_card_ref": "STR-0002",
                    "window_start": _at(1),
                    "window_end": _at(2),
                    "budget_limit": 50.0,
                    "success_criteria": ["win"],
                    "failure_criteria": ["lose"],
                    "risk_level": RiskLevel.LOW.value,
                    "approval_required": False,
                },
                reason="create exp",
            )


def _at(day: int) -> datetime:
    return datetime(2026, 4, day, 0, 0, tzinfo=timezone.utc)


if __name__ == "__main__":
    unittest.main()