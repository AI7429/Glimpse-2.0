from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.ledger.models import LedgerEntryDraft
from src.domain.ledger.profit_service import NetProfitCalculationInput, NetProfitCalculationService
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class NetProfitCalculationServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "ledger.db"
        self.connection = sqlite3.connect(self.db_path)
        self.repository = LedgerRepository(self.connection)
        self.repository.initialize_schema()
        self.service = NetProfitCalculationService(self.repository)

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_calculates_by_window_and_object_with_evidence(self) -> None:
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 10, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-1",
            source_metadata={"original_source_summary": "revenue sync csv"},
            payload={
                "event": "revenue_recorded",
                "amount": 500.0,
                "resource": "revenue",
                "date": "2026-04-10",
                "platform": "douyin",
                "ceu_id": "ceu-1",
                "revenue": 500.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 11, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-1",
            payload={
                "event": "cash_cost_recorded",
                "amount": 100.0,
                "resource": "cost",
                "date": "2026-04-11",
                "platform": "douyin",
                "ceu_id": "ceu-1",
                "cost": 100.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 12, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-1",
            payload={
                "event": "labor_cost_recorded",
                "amount": 80.0,
                "resource": "labor_cost",
                "date": "2026-04-12",
                "platform": "douyin",
                "ceu_id": "ceu-1",
                "labor_cost": 80.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 13, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-1",
            payload={
                "event": "experiment_loss_recorded",
                "amount": 20.0,
                "resource": "experiment_loss",
                "date": "2026-04-13",
                "platform": "douyin",
                "ceu_id": "ceu-1",
                "experiment_loss": 20.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 12, 11, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-2",
            payload={
                "event": "revenue_recorded",
                "amount": 999.0,
                "resource": "revenue",
                "date": "2026-04-12",
                "platform": "douyin",
                "ceu_id": "ceu-2",
                "revenue": 999.0,
            },
        )

        result = self.service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 10, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 13, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-1"},
            )
        )

        self.assertEqual(result.net_profit, 300.0)
        self.assertEqual(result.object_ref, {"ceu_id": "ceu-1"})
        self.assertEqual(len(result.evidence), 4)
        self.assertEqual({item.category for item in result.evidence}, {"revenue", "cash_cost", "labor_cost", "experiment_loss"})
        self.assertEqual(next(item for item in result.evidence if item.category == "revenue").source_summary, "revenue sync csv")

    def test_zero_experiment_loss_window_is_still_complete(self) -> None:
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-zero-loss",
            payload={
                "event": "revenue_recorded",
                "amount": 300.0,
                "resource": "revenue",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-zero-loss",
                "revenue": 300.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 11, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-zero-loss",
            payload={
                "event": "cash_cost_recorded",
                "amount": 50.0,
                "resource": "cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-zero-loss",
                "cost": 50.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 12, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-zero-loss",
            payload={
                "event": "labor_cost_recorded",
                "amount": 40.0,
                "resource": "labor_cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-zero-loss",
                "labor_cost": 40.0,
            },
        )

        result = self.service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 14, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 14, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-zero-loss"},
            )
        )

        self.assertTrue(result.is_complete)
        self.assertTrue(result.comparison_ready)
        self.assertEqual(result.experiment_loss, 0.0)

    def test_excludes_duplicate_samples_and_marks_delayed_window_incomplete(self) -> None:
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-3",
            payload={
                "event": "revenue_recorded",
                "amount": 600.0,
                "resource": "revenue",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-3",
                "revenue": 600.0,
            },
        )
        duplicate = LedgerEntryDraft(
            ledger_type="operating",
            occurred_at=datetime(2026, 4, 14, 10, 5, tzinfo=timezone.utc),
            source_type="manual",
            source_id="ops-ceu-3",
            created_by="operator-1",
            payload={
                "event": "revenue_duplicate",
                "amount": 600.0,
                "resource": "revenue",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-3",
                "revenue": 600.0,
            },
            duplicate_status="duplicate-retained",
            include_in_aggregation=False,
        )
        self.repository.create_entry(duplicate)
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 11, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-3",
            payload={
                "event": "cash_cost_recorded",
                "amount": 120.0,
                "resource": "cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-3",
                "cost": 120.0,
                "is_delayed": True,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 12, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-3",
            payload={
                "event": "labor_cost_recorded",
                "amount": 90.0,
                "resource": "labor_cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-3",
                "labor_cost": 90.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 13, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-3",
            payload={
                "event": "experiment_loss_recorded",
                "amount": 10.0,
                "resource": "experiment_loss",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-3",
                "experiment_loss": 10.0,
            },
        )

        result = self.service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 14, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 14, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-3"},
            )
        )

        self.assertEqual(result.gross_revenue, 600.0)
        self.assertEqual(result.net_profit, 380.0)
        self.assertFalse(result.is_complete)
        self.assertIn("delayed", " ".join(result.incomplete_reasons))
        self.assertEqual(len([item for item in result.evidence if item.category == "revenue"]), 1)

    def test_marks_window_incomplete_when_recorded_after_window_end(self) -> None:
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 10, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-late-record",
            payload={
                "event": "revenue_recorded",
                "amount": 500.0,
                "resource": "revenue",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-late-record",
                "revenue": 500.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 11, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-late-record",
            created_at=datetime(2026, 4, 15, 1, 0, tzinfo=timezone.utc),
            payload={
                "event": "cash_cost_recorded",
                "amount": 100.0,
                "resource": "cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-late-record",
                "cost": 100.0,
            },
        )
        self._create_operating_entry(
            entry_time=datetime(2026, 4, 14, 12, 0, tzinfo=timezone.utc),
            source_id="ops-ceu-late-record",
            payload={
                "event": "labor_cost_recorded",
                "amount": 60.0,
                "resource": "labor_cost",
                "date": "2026-04-14",
                "platform": "douyin",
                "ceu_id": "ceu-late-record",
                "labor_cost": 60.0,
            },
        )

        result = self.service.calculate(
            NetProfitCalculationInput(
                window_start=datetime(2026, 4, 14, 0, 0, tzinfo=timezone.utc),
                window_end=datetime(2026, 4, 14, 23, 59, tzinfo=timezone.utc),
                object_ref={"ceu_id": "ceu-late-record"},
            )
        )

        self.assertFalse(result.is_complete)
        self.assertIn("delayed", " ".join(result.incomplete_reasons))

    def test_supports_consistent_results_across_nested_windows(self) -> None:
        baseline = datetime(2026, 4, 15, 10, 0, tzinfo=timezone.utc)
        for offset, revenue in ((0, 100.0), (3, 120.0), (10, 200.0)):
            day = baseline - timedelta(days=offset)
            suffix = str(offset)
            self._create_operating_entry(
                entry_time=day,
                source_id=f"ops-window-{suffix}",
                payload={
                    "event": "revenue_recorded",
                    "amount": revenue,
                    "resource": "revenue",
                    "date": day.date().isoformat(),
                    "platform": "douyin",
                    "ceu_id": "ceu-window",
                    "revenue": revenue,
                },
            )
            self._create_operating_entry(
                entry_time=day,
                source_id=f"ops-window-{suffix}",
                payload={
                    "event": "cash_cost_recorded",
                    "amount": 10.0,
                    "resource": "cost",
                    "date": day.date().isoformat(),
                    "platform": "douyin",
                    "ceu_id": "ceu-window",
                    "cost": 10.0,
                },
            )
            self._create_operating_entry(
                entry_time=day,
                source_id=f"ops-window-{suffix}",
                payload={
                    "event": "labor_cost_recorded",
                    "amount": 5.0,
                    "resource": "labor_cost",
                    "date": day.date().isoformat(),
                    "platform": "douyin",
                    "ceu_id": "ceu-window",
                    "labor_cost": 5.0,
                },
            )
            self._create_operating_entry(
                entry_time=day,
                source_id=f"ops-window-{suffix}",
                payload={
                    "event": "experiment_loss_recorded",
                    "amount": 2.0,
                    "resource": "experiment_loss",
                    "date": day.date().isoformat(),
                    "platform": "douyin",
                    "ceu_id": "ceu-window",
                    "experiment_loss": 2.0,
                },
            )

        result_7d = self.service.calculate(
            NetProfitCalculationInput(
                window_start=baseline - timedelta(days=7),
                window_end=baseline + timedelta(minutes=1),
                object_ref={"ceu_id": "ceu-window"},
            )
        )
        result_30d = self.service.calculate(
            NetProfitCalculationInput(
                window_start=baseline - timedelta(days=30),
                window_end=baseline + timedelta(minutes=1),
                object_ref={"ceu_id": "ceu-window"},
            )
        )

        self.assertEqual(result_7d.net_profit, 186.0)
        self.assertEqual(result_30d.net_profit, 369.0)
        self.assertTrue(result_7d.is_complete)
        self.assertTrue(result_30d.is_complete)

    def _create_operating_entry(
        self,
        entry_time: datetime,
        source_id: str,
        payload: dict[str, object],
        source_metadata: dict[str, object] | None = None,
        created_at: datetime | None = None,
    ) -> None:
        persisted = self.repository.create_entry(
            LedgerEntryDraft(
                ledger_type="operating",
                occurred_at=entry_time,
                source_type="manual",
                source_id=source_id,
                created_by="operator-1",
                payload=payload,
                source_metadata=source_metadata or {},
            )
        )
        self.connection.execute(
            "UPDATE ledger_entries SET created_at = ? WHERE entry_no = ?",
            ((created_at or entry_time).isoformat(), persisted.entry_no),
        )
        self.connection.commit()


if __name__ == "__main__":
    unittest.main()