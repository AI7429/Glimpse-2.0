import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.domain.ledger.intake_service import (
    AdapterLedgerIntakeRequest,
    DuplicateConflictError,
    DuplicateResolution,
    LedgerIntakeService,
    ManualLedgerIntakeRequest,
)
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class LedgerIntakeServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "ledger.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = LedgerRepository(self.connection)
        self.repository.initialize_schema()
        self.service = LedgerIntakeService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_manual_entry_persists_source_detail_and_query_detail(self) -> None:
        request = ManualLedgerIntakeRequest(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="ceu-001",
            created_by="operator-1",
            payload={
                "price_point": 101.2,
                "instrument": "BTC-USD",
                "date": "2026-04-15",
                "platform": "xhs",
                "track": "spot",
                "competitor_sample": "sample-a",
                "observation_summary": "manual market observation",
            },
            original_source_summary="operator observed xhs competitor post",
        )

        persisted = self.service.record_manual(request)
        detail = self.repository.get_entry_detail(persisted.entry_no)

        self.assertEqual(persisted.source_type, "manual")
        self.assertEqual(detail.source_type, "manual")
        self.assertEqual(detail.source_id, "ceu-001")
        self.assertEqual(detail.created_by, "operator-1")
        self.assertEqual(detail.recorded_at, persisted.created_at)
        self.assertEqual(detail.original_source_summary, "operator observed xhs competitor post")
        self.assertIsNone(detail.adapter_id)

    def test_manual_duplicate_requires_resolution_before_new_fact_is_counted(self) -> None:
        request = ManualLedgerIntakeRequest(
            ledger_type="risk",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="risk-001",
            created_by="operator-1",
            payload={
                "risk_event": "account_warning",
                "severity": "high",
                "date": "2026-04-15",
                "platform": "douyin",
                "account": "main-account",
                "risk_type": "warning",
            },
            original_source_summary="risk console",
        )

        self.service.record_manual(request)

        with self.assertRaises(DuplicateConflictError) as raised:
            self.service.record_manual(request)

        self.assertIn(DuplicateResolution.MERGE.value, raised.exception.allowed_resolutions)
        self.assertIn(DuplicateResolution.ANNOTATE.value, raised.exception.allowed_resolutions)
        self.assertIn(DuplicateResolution.RETAIN.value, raised.exception.allowed_resolutions)

    def test_retained_duplicate_is_excluded_from_aggregation(self) -> None:
        request = ManualLedgerIntakeRequest(
            ledger_type="execution",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="strategy-001",
            created_by="operator-1",
            payload={
                "action": "publish",
                "target": "video-1",
                "result": "success",
                "date": "2026-04-15",
                "ceu_id": "ceu-1",
                "strategy_card_id": "card-1",
                "platform": "douyin",
                "content_form": "video",
                "published_at": "2026-04-15T09:00:00+00:00",
            },
            original_source_summary="manual publish log",
        )

        canonical = self.service.record_manual(request)
        retained = self.service.record_manual(
            request.with_resolution(DuplicateResolution.RETAIN, duplicate_note="keep as duplicate sample"),
        )

        aggregation_entries = self.repository.list_for_aggregation()
        retained_detail = self.repository.get_entry_detail(retained.entry_no)

        self.assertEqual([entry.entry_no for entry in aggregation_entries], [canonical.entry_no])
        self.assertEqual(retained_detail.duplicate_status, "duplicate-retained")
        self.assertFalse(retained_detail.include_in_aggregation)

    def test_adapter_import_persists_adapter_metadata_and_supports_detail_query(self) -> None:
        request = AdapterLedgerIntakeRequest(
            ledger_type="operating",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="ops-001",
            created_by="adapter-runner",
            payload={
                "event": "daily_metrics",
                "amount": 10.5,
                "resource": "revenue",
                "date": "2026-04-15",
                "platform": "douyin",
                "ceu_id": "ceu-ops-1",
                "revenue": 10.5,
                "labor_hours": 1.2,
            },
            adapter_id="ops-feed",
            original_source_summary="daily ops feed",
            source_event_id="evt-001",
        )

        persisted = self.service.import_adapter(request)
        detail = self.repository.get_entry_detail(persisted.entry_no)

        self.assertEqual(persisted.source_type, "adapter")
        self.assertEqual(detail.source_id, "ops-001")
        self.assertEqual(detail.recorded_at, persisted.created_at)
        self.assertEqual(detail.adapter_id, "ops-feed")
        self.assertEqual(detail.source_event_id, "evt-001")
        self.assertEqual(detail.original_source_summary, "daily ops feed")

    def test_adapter_import_is_idempotent_for_repeated_source_event(self) -> None:
        request = AdapterLedgerIntakeRequest(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="market-001",
            created_by="adapter-runner",
            payload={
                "price_point": 101.2,
                "instrument": "BTC-USD",
                "date": "2026-04-15",
                "platform": "binance",
                "track": "spot",
                "competitor_sample": "btcusd-binance",
                "observation_summary": "market feed snapshot",
            },
            adapter_id="market-feed",
            original_source_summary="market feed snapshot",
            source_event_id="evt-001",
        )

        first = self.service.import_adapter(request)
        second = self.service.import_adapter(request)

        self.assertEqual(first.entry_no, second.entry_no)
        self.assertEqual(self.repository.count_entries(), 1)

    def test_adapter_import_is_idempotent_for_repeated_source_batch(self) -> None:
        request = AdapterLedgerIntakeRequest(
            ledger_type="operating",
            occurred_at=datetime(2026, 4, 15, 9, 0, tzinfo=timezone.utc),
            source_id="ops-002",
            created_by="adapter-runner",
            payload={
                "event": "daily_metrics",
                "amount": 16.5,
                "resource": "revenue",
                "date": "2026-04-15",
                "platform": "douyin",
                "ceu_id": "ceu-ops-2",
                "revenue": 16.5,
                "labor_hours": 2.1,
            },
            adapter_id="ops-feed",
            original_source_summary="daily ops batch",
            source_batch_id="batch-001",
        )

        first = self.service.import_adapter(request)
        second = self.service.import_adapter(request)

        self.assertEqual(first.entry_no, second.entry_no)
        self.assertEqual(self.repository.count_entries(), 1)


if __name__ == "__main__":
    unittest.main()