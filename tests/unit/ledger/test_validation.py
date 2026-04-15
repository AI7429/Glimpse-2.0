import unittest
from datetime import datetime, timezone

from src.domain.ledger.models import LedgerEntryDraft
from src.domain.ledger.validators import LedgerValidationError, validate_ledger_entry


class LedgerValidationTests(unittest.TestCase):
    def test_accepts_valid_manual_market_entry(self) -> None:
        draft = LedgerEntryDraft(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_type="manual",
            source_id="ceu-001",
            created_by="operator-1",
            payload={"price_point": 101.2, "instrument": "BTC-USD"},
        )

        normalized = validate_ledger_entry(draft)

        self.assertEqual(normalized.ledger_type, "market")
        self.assertEqual(normalized.source_type, "manual")

    def test_rejects_invalid_source_type(self) -> None:
        draft = LedgerEntryDraft(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_type="skill",
            source_id="ceu-001",
            created_by="operator-1",
            payload={"price_point": 101.2, "instrument": "BTC-USD"},
        )

        with self.assertRaises(LedgerValidationError):
            validate_ledger_entry(draft)

    def test_rejects_missing_minimum_fields(self) -> None:
        draft = LedgerEntryDraft(
            ledger_type="risk",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_type="adapter",
            source_id="risk-001",
            created_by="adapter-risk",
            payload={"severity": "high"},
        )

        with self.assertRaises(LedgerValidationError):
            validate_ledger_entry(draft)

    def test_rejects_invalid_payload_field_types(self) -> None:
        draft = LedgerEntryDraft(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_type="manual",
            source_id="ceu-001",
            created_by="operator-1",
            payload={"price_point": "101.2", "instrument": "BTC-USD"},
        )

        with self.assertRaises(LedgerValidationError):
            validate_ledger_entry(draft)


if __name__ == "__main__":
    unittest.main()