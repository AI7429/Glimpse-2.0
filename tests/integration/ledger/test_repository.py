import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from src.domain.ledger.models import LedgerEntryDraft
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class LedgerRepositoryIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "ledger.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = LedgerRepository(self.connection)
        self.repository.initialize_schema()

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_persists_valid_entry_and_queries_by_source_id(self) -> None:
        occurred_at = datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc)
        draft = LedgerEntryDraft(
            ledger_type="execution",
            occurred_at=occurred_at,
            source_type="manual",
            source_id="strategy-001",
            created_by="operator-1",
            payload={"action": "buy", "target": "BTC", "result": "placed"},
        )

        persisted = self.repository.create_entry(draft)
        queried = self.repository.list_by_source_id("strategy-001")

        self.assertEqual(persisted.source_id, "strategy-001")
        self.assertEqual(len(queried), 1)
        self.assertEqual(queried[0].entry_no, persisted.entry_no)

    def test_rejects_invalid_audit_field_update(self) -> None:
        occurred_at = datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc)
        draft = LedgerEntryDraft(
            ledger_type="operating",
            occurred_at=occurred_at,
            source_type="adapter",
            source_id="ops-001",
            created_by="adapter-1",
            payload={"event": "cost_recorded", "amount": 12.5, "resource": "compute"},
        )

        persisted = self.repository.create_entry(draft)

        with self.assertRaises(ValueError):
            self.repository.update_payload(
                persisted.entry_no,
                {"event": "cost_recorded", "amount": 13.0, "resource": "compute"},
                audit_changes={"source_type": "manual"},
            )

    def test_queries_by_occurred_at_window(self) -> None:
        baseline = datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc)
        earlier = LedgerEntryDraft(
            ledger_type="market",
            occurred_at=baseline - timedelta(hours=1),
            source_type="adapter",
            source_id="market-feed",
            created_by="adapter-market",
            payload={"price_point": 100.1, "instrument": "BTC-USD"},
        )
        inside = LedgerEntryDraft(
            ledger_type="market",
            occurred_at=baseline,
            source_type="adapter",
            source_id="market-feed",
            created_by="adapter-market",
            payload={"price_point": 101.2, "instrument": "BTC-USD"},
        )

        self.repository.create_entry(earlier)
        persisted = self.repository.create_entry(inside)

        queried = self.repository.list_by_occurred_at_window(
            baseline - timedelta(minutes=5),
            baseline + timedelta(minutes=5),
        )

        self.assertEqual([item.entry_no for item in queried], [persisted.entry_no])

    def test_schema_rejects_blank_audit_fields_for_direct_writes(self) -> None:
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                """
                INSERT INTO ledger_entries (
                    id,
                    entry_no,
                    ledger_type,
                    occurred_at,
                    source_type,
                    source_id,
                    payload,
                    created_by,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "manual-id",
                    "LED-999999",
                    "market",
                    occurred_at := datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc).isoformat(),
                    "manual",
                    "   ",
                    '{"price_point": 101.2, "instrument": "BTC-USD"}',
                    "operator-1",
                    occurred_at,
                ),
            )

    def test_create_entry_rolls_back_after_database_failure(self) -> None:
        draft = LedgerEntryDraft(
            ledger_type="execution",
            occurred_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc),
            source_type="manual",
            source_id="strategy-001",
            created_by="operator-1",
            payload={"action": "buy", "target": "BTC", "result": "placed"},
        )
        first = self.repository.create_entry(draft)

        with patch(
            "src.infrastructure.persistence.ledger.repository.uuid.uuid4",
            return_value=first.id,
        ):
            with self.assertRaises(sqlite3.IntegrityError):
                self.repository.create_entry(draft)

        recovered = self.repository.create_entry(
            LedgerEntryDraft(
                ledger_type="execution",
                occurred_at=datetime(2026, 4, 15, 12, 5, tzinfo=timezone.utc),
                source_type="manual",
                source_id="strategy-002",
                created_by="operator-1",
                payload={"action": "sell", "target": "ETH", "result": "placed"},
            )
        )

        self.assertEqual(recovered.source_id, "strategy-002")

    def test_initialize_schema_is_idempotent_for_upgraded_database(self) -> None:
        self.repository.initialize_schema()

        self.repository.initialize_schema()

        persisted = self.repository.create_entry(
            LedgerEntryDraft(
                ledger_type="market",
                occurred_at=datetime(2026, 4, 15, 12, 10, tzinfo=timezone.utc),
                source_type="manual",
                source_id="market-001",
                created_by="operator-1",
                payload={"price_point": 102.4, "instrument": "BTC-USD"},
            )
        )

        self.assertEqual(persisted.source_id, "market-001")


if __name__ == "__main__":
    unittest.main()