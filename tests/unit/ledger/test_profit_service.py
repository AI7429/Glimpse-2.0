from __future__ import annotations

import unittest
from datetime import datetime, timezone

from src.domain.ledger.models import LedgerEntry
from src.domain.ledger.profit_service import NetProfitCalculationInput, NetProfitCalculationService


class InMemoryProfitRepository:
    def __init__(self, entries: list[LedgerEntry]) -> None:
        self.entries = entries

    def list_operating_entries_for_window(
        self,
        window_start: datetime,
        window_end: datetime,
        source_id: str | None = None,
    ) -> list[LedgerEntry]:
        matches = [
            entry
            for entry in self.entries
            if entry.ledger_type == "operating"
            and window_start <= entry.occurred_at <= window_end
            and (source_id is None or entry.source_id == source_id)
        ]
        return sorted(matches, key=lambda entry: (entry.occurred_at, entry.entry_no))


class NetProfitCalculationServiceUnitTests(unittest.TestCase):
    def test_calculates_net_profit_and_excludes_opportunity_value(self) -> None:
        service = NetProfitCalculationService(
            InMemoryProfitRepository(
                [
                    _entry(
                        "LED-000001",
                        {
                            "event": "revenue_recorded",
                            "amount": 1000.0,
                            "resource": "revenue",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-1",
                            "revenue": 1000.0,
                            "estimated_revenue": 9999.0,
                            "opportunity_value": 5000.0,
                        },
                    ),
                    _entry(
                        "LED-000002",
                        {
                            "event": "cash_cost_recorded",
                            "amount": 200.0,
                            "resource": "cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-1",
                            "cost": 200.0,
                        },
                    ),
                    _entry(
                        "LED-000003",
                        {
                            "event": "labor_cost_recorded",
                            "amount": 120.0,
                            "resource": "labor_cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-1",
                            "labor_cost": 120.0,
                        },
                    ),
                    _entry(
                        "LED-000004",
                        {
                            "event": "experiment_loss_recorded",
                            "amount": 30.0,
                            "resource": "experiment_loss",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-1",
                            "experiment_loss": 30.0,
                        },
                    ),
                ]
            )
        )

        result = service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 15, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-1"},
            )
        )

        self.assertEqual(result.gross_revenue, 1000.0)
        self.assertEqual(result.cash_cost, 200.0)
        self.assertEqual(result.labor_cost, 120.0)
        self.assertEqual(result.experiment_loss, 30.0)
        self.assertEqual(result.net_profit, 650.0)
        self.assertTrue(result.is_complete)
        self.assertTrue(result.comparison_ready)
        self.assertEqual([item.entry_no for item in result.evidence], ["LED-000001", "LED-000002", "LED-000003", "LED-000004"])

    def test_zero_experiment_loss_window_remains_complete(self) -> None:
        service = NetProfitCalculationService(
            InMemoryProfitRepository(
                [
                    _entry(
                        "LED-000020",
                        {
                            "event": "revenue_recorded",
                            "amount": 500.0,
                            "resource": "revenue",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-3",
                            "revenue": 500.0,
                        },
                    ),
                    _entry(
                        "LED-000021",
                        {
                            "event": "cash_cost_recorded",
                            "amount": 100.0,
                            "resource": "cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-3",
                            "cost": 100.0,
                        },
                    ),
                    _entry(
                        "LED-000022",
                        {
                            "event": "labor_cost_recorded",
                            "amount": 80.0,
                            "resource": "labor_cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-3",
                            "labor_cost": 80.0,
                        },
                    ),
                ]
            )
        )

        result = service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 15, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-3"},
            )
        )

        self.assertEqual(result.net_profit, 320.0)
        self.assertTrue(result.is_complete)
        self.assertTrue(result.comparison_ready)
        self.assertEqual(result.experiment_loss, 0.0)

    def test_marks_window_incomplete_when_entry_recorded_after_window_end(self) -> None:
        window_end = datetime(2026, 4, 15, 23, 59, tzinfo=timezone.utc)
        service = NetProfitCalculationService(
            InMemoryProfitRepository(
                [
                    _entry(
                        "LED-000030",
                        {
                            "event": "revenue_recorded",
                            "amount": 500.0,
                            "resource": "revenue",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-4",
                            "revenue": 500.0,
                        },
                    ),
                    _entry(
                        "LED-000031",
                        {
                            "event": "cash_cost_recorded",
                            "amount": 100.0,
                            "resource": "cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-4",
                            "cost": 100.0,
                        },
                        created_at=datetime(2026, 4, 16, 0, 5, tzinfo=timezone.utc),
                    ),
                    _entry(
                        "LED-000032",
                        {
                            "event": "labor_cost_recorded",
                            "amount": 50.0,
                            "resource": "labor_cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-4",
                            "labor_cost": 50.0,
                        },
                    ),
                ]
            )
        )

        result = service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
                window_end=window_end,
                object_ref={"ceu_id": "ceu-4"},
            )
        )

        self.assertFalse(result.is_complete)
        self.assertIn("delayed:LED-000031", result.incomplete_reasons)

    def test_evidence_includes_source_summary(self) -> None:
        service = NetProfitCalculationService(
            InMemoryProfitRepository(
                [
                    _entry(
                        "LED-000040",
                        {
                            "event": "revenue_recorded",
                            "amount": 500.0,
                            "resource": "revenue",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-5",
                            "revenue": 500.0,
                        },
                        source_metadata={"original_source_summary": "daily revenue csv"},
                    ),
                    _entry(
                        "LED-000041",
                        {
                            "event": "cash_cost_recorded",
                            "amount": 120.0,
                            "resource": "cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-5",
                            "cost": 120.0,
                        },
                    ),
                    _entry(
                        "LED-000042",
                        {
                            "event": "labor_cost_recorded",
                            "amount": 80.0,
                            "resource": "labor_cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-5",
                            "labor_cost": 80.0,
                        },
                    ),
                ]
            )
        )

        result = service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 15, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-5"},
            )
        )

        revenue_evidence = next(item for item in result.evidence if item.category == "revenue")
        self.assertEqual(revenue_evidence.source_summary, "daily revenue csv")

    def test_marks_result_incomplete_when_cost_missing_or_unconfirmed(self) -> None:
        service = NetProfitCalculationService(
            InMemoryProfitRepository(
                [
                    _entry(
                        "LED-000010",
                        {
                            "event": "revenue_recorded",
                            "amount": 400.0,
                            "resource": "revenue",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-2",
                            "revenue": 400.0,
                        },
                    ),
                    _entry(
                        "LED-000011",
                        {
                            "event": "labor_cost_recorded",
                            "amount": 80.0,
                            "resource": "labor_cost",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-2",
                            "labor_cost": 80.0,
                        },
                    ),
                    _entry(
                        "LED-000012",
                        {
                            "event": "experiment_loss_recorded",
                            "amount": 20.0,
                            "resource": "experiment_loss",
                            "date": "2026-04-15",
                            "platform": "douyin",
                            "ceu_id": "ceu-2",
                            "experiment_loss": 20.0,
                            "is_confirmed": False,
                        },
                    ),
                ]
            )
        )

        result = service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 15, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 15, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-2"},
            )
        )

        self.assertEqual(result.net_profit, 300.0)
        self.assertFalse(result.is_complete)
        self.assertFalse(result.comparison_ready)
        self.assertIn("cash_cost", result.missing_fields)
        self.assertIn("unconfirmed:LED-000012", result.incomplete_reasons)


def _entry(
    entry_no: str,
    payload: dict[str, object],
    source_metadata: dict[str, object] | None = None,
    created_at: datetime | None = None,
) -> LedgerEntry:
    occurred_at = datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc)
    effective_created_at = created_at or occurred_at
    return LedgerEntry(
        id=entry_no,
        entry_no=entry_no,
        ledger_type="operating",
        occurred_at=occurred_at,
        source_type="manual",
        source_id=str(payload.get("ceu_id", "source-1")),
        created_by="operator-1",
        payload=payload,
        source_metadata=source_metadata or {},
        duplicate_status="normal",
        include_in_aggregation=True,
        duplicate_group_id=None,
        duplicate_note=None,
        duplicate_signature=None,
        idempotency_key=None,
        created_at=effective_created_at,
    )


if __name__ == "__main__":
    unittest.main()