from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.domain.approval.models import RiskLevel
from src.domain.critic import CriticEvidenceStatus, CriticService
from src.domain.experiment import ExperimentResultLinkSource, ExperimentService, ExperimentStatus
from src.domain.replay import ReplayService, ReplayTrustState
from src.domain.state_snapshot import StateSnapshotService
from src.domain.strategy.models import StrategyCardEvidence, StrategyCardStatus
from src.domain.strategy.service import StrategyCardService
from src.infrastructure.persistence.critic.repository import CriticRepository
from src.infrastructure.persistence.experiment.repository import ExperimentRepository
from src.infrastructure.persistence.ledger.repository import LedgerRepository
from src.infrastructure.persistence.state_snapshot.repository import StateSnapshotRepository
from src.infrastructure.persistence.strategy.repository import StrategyCardRepository


class ReplayServiceIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "glimpse.db"
        self.connection = sqlite3.connect(self.db_path)
        self.strategy_repository = StrategyCardRepository(self.connection)
        self.strategy_repository.initialize_schema()
        self.experiment_repository = ExperimentRepository(self.connection)
        self.ledger_repository = LedgerRepository(self.connection)
        self.snapshot_repository = StateSnapshotRepository(self.connection)
        self.critic_repository = CriticRepository(self.connection)
        self.critic_repository.initialize_schema()

        self.strategy_service = StrategyCardService(self.strategy_repository)
        self.experiment_service = ExperimentService(
            self.experiment_repository,
            ledger_repository=self.ledger_repository,
        )
        self.snapshot_service = StateSnapshotService(
            self.snapshot_repository,
            experiment_repository=self.experiment_repository,
            ledger_repository=self.ledger_repository,
        )
        self.critic_service = CriticService(
            self.critic_repository,
            experiment_repository=self.experiment_repository,
            state_snapshot_repository=self.snapshot_repository,
        )
        self.replay_service = ReplayService(
            experiment_gateway=self.experiment_service,
            strategy_gateway=self.strategy_service,
            snapshot_gateway=self.snapshot_service,
            critic_gateway=self.critic_service,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.temp_dir.cleanup()

    def test_experiment_replay_contains_ordered_events_and_source_semantics(self) -> None:
        strategy = _strategy(self.strategy_service)
        experiment = _running_experiment(self.experiment_service, strategy.card_no, day=1)
        _link_entry(self.ledger_repository, self.experiment_service, experiment.experiment_no, _execution_entry("SRC-1", day=1), ExperimentResultLinkSource.MANUAL)
        _link_entry(self.ledger_repository, self.experiment_service, experiment.experiment_no, _operating_entry("SRC-2", 220.0, "revenue", day=1), ExperimentResultLinkSource.ADAPTER)
        _link_entry(self.ledger_repository, self.experiment_service, experiment.experiment_no, _risk_entry("SRC-3", "low", day=1), ExperimentResultLinkSource.MANUAL)
        self.snapshot_service.generate_for_experiment(experiment.experiment_no, generated_by="operator-1")
        self.critic_service.evaluate_experiment(experiment.experiment_no, generated_by="operator-1")

        replay = self.replay_service.get_experiment_replay(experiment.experiment_no)

        event_types = [event.event_type for event in replay.events]
        marker_codes = {marker.code for marker in replay.semantic_markers}
        self.assertIn("experiment-transition", event_types)
        self.assertIn("result-link", event_types)
        self.assertIn("state-snapshot", event_types)
        self.assertIn("critic-evaluation", event_types)
        self.assertIn("manual-source", marker_codes)
        self.assertIn("adapter-source", marker_codes)
        self.assertEqual(replay.trust_state, ReplayTrustState.QUALIFIED)

    def test_strategy_replay_comparison_and_export_degradation(self) -> None:
        strategy = _strategy(self.strategy_service)
        first = _running_experiment(self.experiment_service, strategy.card_no, day=1)
        second = _running_experiment(self.experiment_service, strategy.card_no, day=5)

        for draft, source in (
            (_execution_entry("SRC-4", day=1), ExperimentResultLinkSource.MANUAL),
            (_operating_entry("SRC-5", 160.0, "revenue", day=1), ExperimentResultLinkSource.ADAPTER),
            (_risk_entry("SRC-6", "low", day=1), ExperimentResultLinkSource.MANUAL),
        ):
            _link_entry(self.ledger_repository, self.experiment_service, first.experiment_no, draft, source)
        for draft, source in (
            (_execution_entry("SRC-7", day=5), ExperimentResultLinkSource.MANUAL),
            (_operating_entry("SRC-8", 10.0, "revenue", day=5), ExperimentResultLinkSource.MANUAL),
        ):
            _link_entry(self.ledger_repository, self.experiment_service, second.experiment_no, draft, source)

        self.snapshot_service.generate_for_experiment(first.experiment_no, generated_by="operator-1")
        self.snapshot_service.generate_for_experiment(second.experiment_no, generated_by="operator-1")
        self.critic_service.evaluate_experiment(first.experiment_no, generated_by="operator-1")
        self.critic_service.evaluate_experiment(second.experiment_no, generated_by="operator-1")

        replay = self.replay_service.get_strategy_replay(strategy.card_no)
        rows = self.replay_service.compare_experiments_by_window(
            window_start=_at(1),
            window_end=_at(10),
            strategy_card_ref=strategy.card_no,
        )
        exported = self.replay_service.export_replay(replay, semantic_fields_supported=False)

        self.assertEqual(replay.subject_id, strategy.card_no)
        self.assertEqual(len(rows), 2)
        self.assertTrue(any(row.evidence_status == CriticEvidenceStatus.EVIDENCE_INSUFFICIENT.value for row in rows))
        self.assertEqual(exported.trust_state, ReplayTrustState.SEMANTIC_DEGRADED)
        self.assertEqual(exported.degraded_reason, "semantic-fields-not-supported")


def _strategy(service: StrategyCardService):
    strategy = service.create(
        track="growth",
        platforms=["youtube"],
        frontstage_roles=["host"],
        content_format="short-video",
        revenue_path="ads",
        known_risks=["copyright"],
        created_by="operator-1",
    )
    service.transition(
        strategy.card_no,
        to_status=StrategyCardStatus.RETAIN,
        reason="stable baseline",
        basis=StrategyCardEvidence(
            source_type="critic",
            source_ref="EVA-BASE",
            summary="baseline retained",
            thirty_day_win_rate=0.6,
            thirty_day_profit_contribution=120.0,
        ),
        changed_by="operator-1",
    )
    return strategy


def _running_experiment(service: ExperimentService, strategy_card_ref: str, *, day: int):
    experiment = service.create(
        hypothesis=f"replay integration {day}",
        ceu_ref="CEU-1",
        strategy_card_ref=strategy_card_ref,
        window_start=_at(day),
        window_end=_at(day + 1),
        budget_limit=100.0,
        success_criteria=["ctr improves"],
        failure_criteria=["ctr drops"],
        risk_level=RiskLevel.LOW,
        approval_required=False,
        created_by="operator-1",
    )
    service.transition(experiment.experiment_no, to_status=ExperimentStatus.APPROVED, reason="ready", changed_by="operator-1")
    running = service.transition(experiment.experiment_no, to_status=ExperimentStatus.RUNNING, reason="start", changed_by="operator-1")
    return running.experiment


def _link_entry(ledger_repository, experiment_service, experiment_no: str, draft, source):
    entry = ledger_repository.create_entry(draft)
    experiment_service.link_result_entry(
        experiment_no,
        entry_no=entry.entry_no,
        link_source=source,
        linked_by="operator-1",
    )


def _execution_entry(source_id: str, *, day: int):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="execution",
        occurred_at=_at(day),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"action": "launch", "target": "thumbnail", "result": "improved"},
    )


def _operating_entry(source_id: str, amount: float, resource: str, *, day: int):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="operating",
        occurred_at=_at(day),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"event": "operating", "amount": amount, "resource": resource},
    )


def _risk_entry(source_id: str, severity: str, *, day: int):
    from src.domain.ledger.models import LedgerEntryDraft

    return LedgerEntryDraft(
        ledger_type="risk",
        occurred_at=_at(day),
        source_type="manual",
        source_id=source_id,
        created_by="operator-1",
        payload={"risk_event": "complaint", "severity": severity},
    )


def _at(day: int) -> datetime:
    return datetime(2026, 4, 1, 0, 0, tzinfo=timezone.utc) + timedelta(days=day - 1)


if __name__ == "__main__":
    unittest.main()