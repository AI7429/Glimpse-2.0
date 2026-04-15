import unittest
from datetime import datetime, timezone

from src.domain.ledger.intake_service import (
    AdapterLedgerIntakeRequest,
    DuplicateResolution,
    ManualLedgerIntakeRequest,
)
from src.domain.ledger.validators import LedgerValidationError


class LedgerIntakeRequestValidationTests(unittest.TestCase):
    def test_adapter_request_requires_event_or_batch_identifier(self) -> None:
        request = AdapterLedgerIntakeRequest(
            ledger_type="market",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_id="market-1",
            created_by="adapter-runner",
            payload={
                "price_point": 101.2,
                "instrument": "BTC-USD",
                "date": "2026-04-15",
                "platform": "binance",
                "track": "spot",
                "competitor_sample": "btcusd-binance",
                "observation_summary": "btc spot price snapshot",
            },
            adapter_id="market-feed",
            original_source_summary="market feed snapshot",
        )

        with self.assertRaises(LedgerValidationError):
            request.to_draft()

    def test_manual_note_resolution_requires_note_text(self) -> None:
        request = ManualLedgerIntakeRequest(
            ledger_type="risk",
            occurred_at=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
            source_id="risk-1",
            created_by="operator-1",
            payload={
                "risk_event": "account_warning",
                "severity": "high",
                "date": "2026-04-15",
                "platform": "douyin",
                "account": "main-account",
                "risk_type": "warning",
            },
            original_source_summary="operator note",
        )

        with self.assertRaises(LedgerValidationError):
            request.with_resolution(DuplicateResolution.ANNOTATE)


if __name__ == "__main__":
    unittest.main()