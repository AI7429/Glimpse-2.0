from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from src.domain.ceu.models import CEUDraft, CEUGovernanceSnapshot, CEULedgerSummary, CEURecord, CEUStatus
from src.domain.ceu.service import CEUService
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardRecord, StrategyCardStatus


class InMemoryCEURepository:
    def __init__(self) -> None:
        self.sequence = 0
        self.records: dict[str, CEURecord] = {}

    def create(self, draft: CEUDraft) -> CEURecord:
        self.sequence += 1
        now = datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc)
        record = CEURecord(
            id=f"ceu-id-{self.sequence}",
            ceu_no=f"CEU-{self.sequence:04d}",
            hypothesis=draft.hypothesis,
            parent_asset_ref=draft.parent_asset_ref,
            target_frontstage=draft.target_frontstage,
            platform_variants=draft.platform_variants,
            relationship_summary=draft.relationship_summary,
            owner=draft.owner,
            created_by=draft.created_by,
            status=draft.status,
            governance=draft.governance,
            created_at=now,
            updated_at=now,
            last_status_change_at=now,
            last_status_change_reason=draft.last_status_change_reason,
            last_status_changed_by=draft.last_status_changed_by,
        )
        self.records[record.ceu_no] = record
        return record

    def get_by_ceu_no(self, ceu_no: str) -> CEURecord:
        return self.records[ceu_no]

    def update(self, ceu_no: str, **changes: object) -> CEURecord:
        record = self.records[ceu_no]
        updated = replace(record, **changes)
        self.records[ceu_no] = updated
        return updated

    def list_by_statuses(self, statuses: tuple[CEUStatus, ...]) -> list[CEURecord]:
        return [record for record in self.records.values() if record.status in statuses]

    def list_all(self) -> list[CEURecord]:
        return list(self.records.values())


class StaticSummaryProvider:
    def __init__(self, summaries: dict[str, CEULedgerSummary]) -> None:
        self.summaries = summaries

    def load(self, ceu_no: str) -> CEULedgerSummary:
        return self.summaries.get(ceu_no, CEULedgerSummary())


class InMemoryStrategyReader:
    def __init__(self, cards: dict[str, StrategyCardRecord]) -> None:
        self.cards = cards

    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        return self.cards[card_no]


class InMemoryCEUStrategyAssociationRepository:
    def __init__(self) -> None:
        self.by_ceu: dict[str, list[dict[str, object]]] = {}

    def associate(
        self,
        ceu_no: str,
        strategy_card_no: str,
        *,
        associated_by: str,
        association_reason: str,
    ) -> dict[str, object]:
        items = self.by_ceu.setdefault(ceu_no, [])
        for item in items:
            if item["strategy_card_no"] == strategy_card_no:
                return item
        record = {
            "ceu_no": ceu_no,
            "strategy_card_no": strategy_card_no,
            "associated_by": associated_by,
            "association_reason": association_reason,
            "associated_at": datetime(2026, 4, 16, 8, 0, tzinfo=timezone.utc),
        }
        items.append(record)
        return record

    def remove(self, ceu_no: str, strategy_card_no: str) -> None:
        self.by_ceu[ceu_no] = [
            item for item in self.by_ceu.get(ceu_no, []) if item["strategy_card_no"] != strategy_card_no
        ]

    def list_by_ceu(self, ceu_no: str) -> list[dict[str, object]]:
        return list(self.by_ceu.get(ceu_no, []))

    def list_by_strategy_card(self, strategy_card_no: str) -> list[dict[str, object]]:
        return [
            item
            for items in self.by_ceu.values()
            for item in items
            if item["strategy_card_no"] == strategy_card_no
        ]


class CEUServiceUnitTests(unittest.TestCase):
    def test_list_default_candidates_blocks_active_records_without_valid_association(self) -> None:
        repository = InMemoryCEURepository()
        strategy_reader = InMemoryStrategyReader(
            {
                "STR-0001": StrategyCardRecord(
                    id="card-id-1",
                    card_no="STR-0001",
                    track="track-1",
                    platforms=("douyin",),
                    frontstage_roles=("acquisition",),
                    content_format="video",
                    revenue_path="ads",
                    known_risks=("policy",),
                    latest_result_evidence=StrategyCardEvidence(
                        source_type="critic",
                        source_ref="critic-1",
                        summary="good result",
                        thirty_day_win_rate=0.4,
                        thirty_day_profit_contribution=320.0,
                    ),
                    status=StrategyCardStatus.RETAIN,
                    created_by="operator-1",
                    created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    updated_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_reason="created",
                    last_transition_basis=None,
                    last_transition_by="operator-1",
                ),
                "STR-0002": StrategyCardRecord(
                    id="card-id-2",
                    card_no="STR-0002",
                    track="track-2",
                    platforms=("xhs",),
                    frontstage_roles=("retention",),
                    content_format="graphic",
                    revenue_path="commerce",
                    known_risks=("market",),
                    latest_result_evidence=None,
                    status=StrategyCardStatus.RETIRED,
                    created_by="operator-2",
                    created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    updated_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_reason="retired",
                    last_transition_basis=None,
                    last_transition_by="operator-2",
                ),
            }
        )
        associations = InMemoryCEUStrategyAssociationRepository()
        service = CEUService(
            repository,
            StaticSummaryProvider({}),
            strategy_reader=strategy_reader,
            association_repository=associations,
            governance_default_owner="governance-default",
        )
        valid = service.create(
            hypothesis="valid ceu",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-1"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-1",
            created_by="owner-1",
        )
        retired_only = service.create(
            hypothesis="retired only",
            parent_asset_ref="asset-2",
            target_frontstage="retention",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-2"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-2",
            created_by="owner-2",
        )
        missing = service.create(
            hypothesis="missing association",
            parent_asset_ref="asset-3",
            target_frontstage="monetization",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-3"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="owner-3",
        )
        associations.associate(valid.ceu_no, "STR-0001", associated_by="owner-1", association_reason="fit")
        associations.associate(retired_only.ceu_no, "STR-0002", associated_by="owner-2", association_reason="legacy")

        candidates = service.list_default_candidates()

        self.assertEqual([item.ceu_no for item in candidates], [valid.ceu_no])
        self.assertEqual(repository.get_by_ceu_no(retired_only.ceu_no).status, CEUStatus.NEEDS_COMPLETION)
        self.assertEqual(repository.get_by_ceu_no(missing.ceu_no).status, CEUStatus.NEEDS_COMPLETION)
        self.assertEqual(
            repository.get_by_ceu_no(missing.ceu_no).governance.responsible_party,
            "governance-default",
        )
        self.assertIn(
            "strategy-card-association-missing",
            repository.get_by_ceu_no(missing.ceu_no).governance.missing_items,
        )

    def test_request_restore_uses_association_repository_instead_of_summary_only(self) -> None:
        repository = InMemoryCEURepository()
        strategy_reader = InMemoryStrategyReader(
            {
                "STR-0009": StrategyCardRecord(
                    id="card-id-9",
                    card_no="STR-0009",
                    track="track-9",
                    platforms=("douyin",),
                    frontstage_roles=("acquisition",),
                    content_format="video",
                    revenue_path="ads",
                    known_risks=("policy",),
                    latest_result_evidence=None,
                    status=StrategyCardStatus.RETAIN,
                    created_by="operator-9",
                    created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    updated_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_reason="created",
                    last_transition_basis=None,
                    last_transition_by="operator-9",
                )
            }
        )
        associations = InMemoryCEUStrategyAssociationRepository()
        service = CEUService(
            repository,
            StaticSummaryProvider({
                "CEU-0001": CEULedgerSummary(risk_summary={"latest_risk_level": "low"})
            }),
            strategy_reader=strategy_reader,
            association_repository=associations,
        )
        created = service.create(
            hypothesis="restore ceu",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-1"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-1",
            created_by="owner-1",
        )
        associations.associate(created.ceu_no, "STR-0009", associated_by="owner-1", association_reason="fit")
        service.archive(created.ceu_no, changed_by="owner-1", reason="pause")

        restored = service.request_restore(created.ceu_no, requested_by="owner-1", reason="resume")

        self.assertTrue(restored.restored)
        self.assertEqual(restored.ceu.status, CEUStatus.ACTIVE)

    def test_update_does_not_overwrite_last_status_change_fields(self) -> None:
        repository = InMemoryCEURepository()
        service = CEUService(repository, StaticSummaryProvider({}))
        created = service.create(
            hypothesis="before",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-1"}],
            relationship_summary={"strategy_card_refs": ["STR-0001"]},
            owner="owner-1",
            created_by="owner-1",
        )

        updated = service.update(
            created.ceu_no,
            hypothesis="after",
            updated_by="owner-1",
            reason="edit hypothesis",
        )

        self.assertEqual(updated.last_status_change_at, created.last_status_change_at)
        self.assertEqual(updated.last_status_change_reason, created.last_status_change_reason)
        self.assertEqual(updated.last_status_changed_by, created.last_status_changed_by)

    def test_restore_failure_assigns_default_owner_and_blocks_retry(self) -> None:
        repository = InMemoryCEURepository()
        service = CEUService(
            repository,
            StaticSummaryProvider({}),
            governance_default_owner="governance-default",
        )
        created = service.create(
            hypothesis="test hypothesis",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-1"}],
            relationship_summary={"strategy_card_refs": []},
            owner=None,
            created_by="operator-1",
        )
        archived = service.archive(created.ceu_no, changed_by="operator-1", reason="pause")

        result = service.request_restore(archived.ceu_no, requested_by="operator-1", reason="resume attempt")

        self.assertFalse(result.restored)
        self.assertEqual(result.ceu.status, CEUStatus.NEEDS_COMPLETION)
        self.assertIsNone(result.ceu.owner)
        self.assertEqual(result.responsible_party, "governance-default")
        self.assertTrue(result.retry_blocked)
        self.assertIn("strategy-card-association-missing", result.missing_items)
        self.assertIn("risk-summary-missing", result.missing_items)

    def test_governance_check_escalates_once_when_review_due_expires(self) -> None:
        repository = InMemoryCEURepository()
        overdue = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
        record = repository.create(
            CEUDraft(
                hypothesis="overdue ceu",
                parent_asset_ref="asset-2",
                target_frontstage="retention",
                platform_variants=({"platform": "xhs", "variant_ref": "variant-2"},),
                relationship_summary={"strategy_card_refs": ["STR-0001"]},
                owner="operator-2",
                created_by="operator-2",
                status=CEUStatus.NEEDS_COMPLETION,
                governance=CEUGovernanceSnapshot(
                    responsible_party="operator-2",
                    missing_items=("risk-summary-missing",),
                    review_due_at=overdue,
                    governance_status="remediation-required",
                    governance_priority="normal",
                    retry_blocked=True,
                ),
                last_status_change_reason="restore blocked",
                last_status_changed_by="operator-2",
            )
        )
        service = CEUService(repository, StaticSummaryProvider({}), governance_default_owner="governance-default")

        first = service.run_governance_check(as_of=overdue + timedelta(days=1))
        second = service.run_governance_check(as_of=overdue + timedelta(days=2))

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].ceu_no, record.ceu_no)
        self.assertEqual(first[0].status, CEUStatus.NEEDS_GOVERNANCE)
        self.assertEqual(first[0].governance.governance_priority, "high")
        self.assertEqual(len(second), 0)

    def test_failed_restore_does_not_downgrade_escalated_governance_state(self) -> None:
        repository = InMemoryCEURepository()
        escalated_at = datetime(2026, 4, 12, 12, 0, tzinfo=timezone.utc)
        record = repository.create(
            CEUDraft(
                hypothesis="escalated ceu",
                parent_asset_ref="asset-3",
                target_frontstage="retention",
                platform_variants=({"platform": "xhs", "variant_ref": "variant-3"},),
                relationship_summary={"strategy_card_refs": []},
                owner=None,
                created_by="operator-3",
                status=CEUStatus.NEEDS_GOVERNANCE,
                governance=CEUGovernanceSnapshot(
                    responsible_party="governance-default",
                    missing_items=("strategy-card-ref-missing",),
                    review_due_at=datetime(2026, 4, 13, 12, 0, tzinfo=timezone.utc),
                    governance_status="escalated",
                    governance_priority="high",
                    retry_blocked=True,
                    escalated_at=escalated_at,
                    escalation_reason="review deadline exceeded",
                ),
                last_status_change_reason="governance escalation",
                last_status_changed_by="governance-default",
            )
        )
        service = CEUService(repository, StaticSummaryProvider({}), governance_default_owner="governance-default")

        result = service.request_restore(record.ceu_no, requested_by="operator-3", reason="retry restore")

        self.assertFalse(result.restored)
        self.assertEqual(result.ceu.status, CEUStatus.NEEDS_GOVERNANCE)
        self.assertEqual(result.ceu.governance.governance_priority, "high")
        self.assertEqual(result.ceu.governance.escalated_at, escalated_at)

    def test_list_default_candidates_returns_only_active_records(self) -> None:
        repository = InMemoryCEURepository()
        strategy_reader = InMemoryStrategyReader(
            {
                "STR-0001": StrategyCardRecord(
                    id="card-id-1",
                    card_no="STR-0001",
                    track="track-1",
                    platforms=("douyin",),
                    frontstage_roles=("acquisition",),
                    content_format="video",
                    revenue_path="ads",
                    known_risks=("policy",),
                    latest_result_evidence=None,
                    status=StrategyCardStatus.RETAIN,
                    created_by="owner-1",
                    created_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    updated_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_at=datetime(2026, 4, 16, 0, 0, tzinfo=timezone.utc),
                    last_transition_reason="created",
                    last_transition_basis=None,
                    last_transition_by="owner-1",
                )
            }
        )
        associations = InMemoryCEUStrategyAssociationRepository()
        service = CEUService(
            repository,
            StaticSummaryProvider({}),
            strategy_reader=strategy_reader,
            association_repository=associations,
        )
        active = service.create(
            hypothesis="active ceu",
            parent_asset_ref="asset-1",
            target_frontstage="acquisition",
            platform_variants=[{"platform": "douyin", "variant_ref": "variant-1"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-1",
            created_by="owner-1",
        )
        associations.associate(active.ceu_no, "STR-0001", associated_by="owner-1", association_reason="fit")
        archived = service.create(
            hypothesis="archived ceu",
            parent_asset_ref="asset-2",
            target_frontstage="retention",
            platform_variants=[{"platform": "xhs", "variant_ref": "variant-2"}],
            relationship_summary={"strategy_card_refs": []},
            owner="owner-2",
            created_by="owner-2",
        )
        service.archive(archived.ceu_no, changed_by="owner-2", reason="pause")

        candidates = service.list_default_candidates()

        self.assertEqual([item.ceu_no for item in candidates], [active.ceu_no])


if __name__ == "__main__":
    unittest.main()