from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from src.domain.approval.models import RiskLevel
from src.domain.experiment.models import (
    ExperimentDraft,
    ExperimentResultLink,
    ExperimentResultLinkSource,
    ExperimentRecord,
    ExperimentStatus,
    ExperimentTransitionEntry,
    SharedAttributionAllocation,
    SharedAttributionStatus,
)
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class ExperimentRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        LedgerRepository(self.connection).initialize_schema()

    def create(self, draft: ExperimentDraft) -> ExperimentRecord:
        now = _utc_now()
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO experiment_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            experiment_no = f"EXP-{sequence_id:04d}"
            experiment_id = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO experiments (
                    id,
                    experiment_no,
                    hypothesis,
                    ceu_ref,
                    strategy_card_ref,
                    window_start,
                    window_end,
                    budget_limit,
                    success_criteria,
                    failure_criteria,
                    risk_level,
                    approval_required,
                    execution_result,
                    critic_conclusion,
                    data_insufficient,
                    status,
                    created_by,
                    created_at,
                    updated_at,
                    last_transition_at,
                    last_transition_reason,
                    last_transition_by,
                    terminal_reason,
                    terminal_at,
                    terminal_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    experiment_id,
                    experiment_no,
                    draft.hypothesis,
                    draft.ceu_ref,
                    draft.strategy_card_ref,
                    _to_iso(draft.window_start),
                    _to_iso(draft.window_end),
                    draft.budget_limit,
                    json.dumps(list(draft.success_criteria), sort_keys=True),
                    json.dumps(list(draft.failure_criteria), sort_keys=True),
                    draft.risk_level.value,
                    1 if draft.approval_required else 0,
                    draft.execution_result,
                    draft.critic_conclusion,
                    1 if draft.data_insufficient else 0,
                    draft.status.value,
                    draft.created_by,
                    _to_iso(now),
                    _to_iso(now),
                    _to_iso(now),
                    draft.last_transition_reason,
                    draft.last_transition_by,
                    draft.terminal_reason,
                    _to_iso(draft.terminal_at) if draft.terminal_at is not None else None,
                    draft.terminal_by,
                ),
            )
            entry = ExperimentTransitionEntry(
                from_status=ExperimentStatus.DRAFT,
                to_status=ExperimentStatus.DRAFT,
                reason="created",
                changed_by=draft.created_by,
                changed_at=now,
                blocked=False,
                metadata={"created": True},
            )
            self._insert_history(cursor, experiment_no, entry)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_experiment_no(experiment_no)

    def get_by_experiment_no(self, experiment_no: str) -> ExperimentRecord:
        row = self.connection.execute(
            "SELECT * FROM experiments WHERE experiment_no = ?",
            (experiment_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"experiment not found: {experiment_no}")
        return _row_to_experiment(row)

    def update(self, experiment_no: str, **changes) -> ExperimentRecord:
        current = self.get_by_experiment_no(experiment_no)
        fields = {
            "hypothesis": current.hypothesis,
            "ceu_ref": current.ceu_ref,
            "strategy_card_ref": current.strategy_card_ref,
            "window_start": current.window_start,
            "window_end": current.window_end,
            "budget_limit": current.budget_limit,
            "success_criteria": current.success_criteria,
            "failure_criteria": current.failure_criteria,
            "approval_required": current.approval_required,
            "execution_result": current.execution_result,
            "critic_conclusion": current.critic_conclusion,
            "data_insufficient": current.data_insufficient,
            "status": current.status,
            "updated_at": current.updated_at,
            "last_transition_at": current.last_transition_at,
            "last_transition_reason": current.last_transition_reason,
            "last_transition_by": current.last_transition_by,
            "terminal_reason": current.terminal_reason,
            "terminal_at": current.terminal_at,
            "terminal_by": current.terminal_by,
        }
        fields.update(changes)
        status = fields["status"]
        if not isinstance(status, ExperimentStatus):
            raise TypeError("status must be ExperimentStatus")
        self.connection.execute(
            """
            UPDATE experiments
            SET hypothesis = ?,
                ceu_ref = ?,
                strategy_card_ref = ?,
                window_start = ?,
                window_end = ?,
                budget_limit = ?,
                success_criteria = ?,
                failure_criteria = ?,
                approval_required = ?,
                execution_result = ?,
                critic_conclusion = ?,
                data_insufficient = ?,
                status = ?,
                updated_at = ?,
                last_transition_at = ?,
                last_transition_reason = ?,
                last_transition_by = ?,
                terminal_reason = ?,
                terminal_at = ?,
                terminal_by = ?
            WHERE experiment_no = ?
            """,
            (
                fields["hypothesis"],
                fields["ceu_ref"],
                fields["strategy_card_ref"],
                _to_iso(fields["window_start"]),
                _to_iso(fields["window_end"]),
                fields["budget_limit"],
                json.dumps(list(fields["success_criteria"]), sort_keys=True),
                json.dumps(list(fields["failure_criteria"]), sort_keys=True),
                1 if fields["approval_required"] else 0,
                fields["execution_result"],
                fields["critic_conclusion"],
                1 if fields["data_insufficient"] else 0,
                status.value,
                _to_iso(fields["updated_at"]),
                _to_iso(fields["last_transition_at"]),
                fields["last_transition_reason"],
                fields["last_transition_by"],
                fields["terminal_reason"],
                _to_iso(fields["terminal_at"]) if fields["terminal_at"] is not None else None,
                fields["terminal_by"],
                experiment_no,
            ),
        )
        self.connection.commit()
        return self.get_by_experiment_no(experiment_no)

    def list_by_strategy_card_ref(self, strategy_card_ref: str) -> list[ExperimentRecord]:
        rows = self.connection.execute(
            "SELECT * FROM experiments WHERE strategy_card_ref = ? ORDER BY created_at ASC, experiment_no ASC",
            (strategy_card_ref,),
        ).fetchall()
        return [_row_to_experiment(row) for row in rows]

    def list_by_window(
        self,
        *,
        window_start: datetime,
        window_end: datetime,
    ) -> list[ExperimentRecord]:
        rows = self.connection.execute(
            """
            SELECT * FROM experiments
            WHERE window_start <= ? AND window_end >= ?
            ORDER BY window_start ASC, experiment_no ASC
            """,
            (_to_iso(window_end), _to_iso(window_start)),
        ).fetchall()
        return [_row_to_experiment(row) for row in rows]

    def list_all(self) -> list[ExperimentRecord]:
        rows = self.connection.execute(
            "SELECT * FROM experiments ORDER BY created_at ASC, experiment_no ASC"
        ).fetchall()
        return [_row_to_experiment(row) for row in rows]


    def append_history(self, experiment_no: str, entry: ExperimentTransitionEntry) -> ExperimentTransitionEntry:
        self._insert_history(self.connection, experiment_no, entry)
        self.connection.commit()
        return entry

    def transition_with_history(
        self,
        experiment_no: str,
        *,
        entry: ExperimentTransitionEntry,
        status: ExperimentStatus,
        updated_at: datetime,
        last_transition_at: datetime,
        last_transition_reason: str,
        last_transition_by: str,
        execution_result: str | None,
        critic_conclusion: str | None,
        data_insufficient: bool,
        terminal_reason: str | None,
        terminal_at: datetime | None,
        terminal_by: str | None,
    ) -> tuple[ExperimentRecord, ExperimentTransitionEntry]:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            self._insert_history(cursor, experiment_no, entry)
            cursor.execute(
                """
                UPDATE experiments
                SET status = ?,
                    updated_at = ?,
                    last_transition_at = ?,
                    last_transition_reason = ?,
                    last_transition_by = ?,
                    execution_result = ?,
                    critic_conclusion = ?,
                    data_insufficient = ?,
                    terminal_reason = ?,
                    terminal_at = ?,
                    terminal_by = ?
                WHERE experiment_no = ?
                """,
                (
                    status.value,
                    _to_iso(updated_at),
                    _to_iso(last_transition_at),
                    last_transition_reason,
                    last_transition_by,
                    execution_result,
                    critic_conclusion,
                    1 if data_insufficient else 0,
                    terminal_reason,
                    _to_iso(terminal_at) if terminal_at is not None else None,
                    terminal_by,
                    experiment_no,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_experiment_no(experiment_no), entry

    def list_history(self, experiment_no: str) -> list[ExperimentTransitionEntry]:
        rows = self.connection.execute(
            """
            SELECT * FROM experiment_transition_history
            WHERE experiment_no = ?
            ORDER BY changed_at ASC, id ASC
            """,
            (experiment_no,),
        ).fetchall()
        return [_row_to_transition(row) for row in rows]

    def create_result_link(
        self,
        *,
        experiment_no: str,
        entry_no: str,
        ledger_type: str,
        entry_source_type: str,
        entry_source_id: str,
        link_source: ExperimentResultLinkSource,
        linked_by: str,
        linked_at: datetime,
        shared_group_ref: str | None = None,
        shared_attribution_status: SharedAttributionStatus = SharedAttributionStatus.NONE,
        include_in_formal_aggregation: bool = True,
    ) -> ExperimentResultLink:
        self.connection.execute(
            """
            INSERT INTO experiment_result_links (
                id,
                experiment_no,
                entry_no,
                ledger_type,
                entry_source_type,
                entry_source_id,
                link_source,
                linked_by,
                linked_at,
                shared_group_ref,
                shared_attribution_status,
                include_in_formal_aggregation
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                experiment_no,
                entry_no,
                ledger_type,
                entry_source_type,
                entry_source_id,
                link_source.value,
                linked_by,
                _to_iso(linked_at),
                shared_group_ref,
                shared_attribution_status.value,
                1 if include_in_formal_aggregation else 0,
            ),
        )
        self.connection.commit()
        return self.get_result_link(experiment_no=experiment_no, entry_no=entry_no)

    def get_result_link(self, *, experiment_no: str, entry_no: str) -> ExperimentResultLink:
        row = self.connection.execute(
            """
            SELECT * FROM experiment_result_links
            WHERE experiment_no = ? AND entry_no = ?
            LIMIT 1
            """,
            (experiment_no, entry_no),
        ).fetchone()
        if row is None:
            raise LookupError(f"result link not found: {experiment_no}:{entry_no}")
        return _row_to_result_link(row, self._list_allocations_for_group(row["shared_group_ref"]))

    def list_result_links(self, experiment_no: str) -> list[ExperimentResultLink]:
        rows = self.connection.execute(
            """
            SELECT * FROM experiment_result_links
            WHERE experiment_no = ?
            ORDER BY linked_at ASC, entry_no ASC
            """,
            (experiment_no,),
        ).fetchall()
        return [_row_to_result_link(row, self._list_allocations_for_group(row["shared_group_ref"])) for row in rows]

    def list_result_links_for_entry(self, entry_no: str) -> list[ExperimentResultLink]:
        rows = self.connection.execute(
            """
            SELECT * FROM experiment_result_links
            WHERE entry_no = ?
            ORDER BY linked_at ASC, experiment_no ASC
            """,
            (entry_no,),
        ).fetchall()
        return [_row_to_result_link(row, self._list_allocations_for_group(row["shared_group_ref"])) for row in rows]

    def replace_shared_attribution(
        self,
        *,
        entry_no: str,
        share_group_ref: str,
        status: SharedAttributionStatus,
        include_in_formal_aggregation: bool,
        allocations: list[SharedAttributionAllocation],
        updated_by: str,
        updated_at: datetime,
    ) -> list[ExperimentResultLink]:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute(
                "DELETE FROM shared_attribution_allocations WHERE share_group_ref = ?",
                (share_group_ref,),
            )
            for allocation in allocations:
                cursor.execute(
                    """
                    INSERT INTO shared_attribution_allocations (
                        id,
                        share_group_ref,
                        subject_type,
                        subject_id,
                        allocation_percentage,
                        created_by,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        allocation.share_group_ref,
                        allocation.subject_type,
                        allocation.subject_id,
                        allocation.allocation_percentage,
                        updated_by,
                        _to_iso(updated_at),
                    ),
                )
            cursor.execute(
                """
                UPDATE experiment_result_links
                SET shared_group_ref = ?,
                    shared_attribution_status = ?,
                    include_in_formal_aggregation = ?
                WHERE entry_no = ?
                """,
                (
                    share_group_ref,
                    status.value,
                    1 if include_in_formal_aggregation else 0,
                    entry_no,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.list_result_links_for_entry(entry_no)

    def create_result_links_with_shared_attribution(
        self,
        *,
        links: list[ExperimentResultLink],
        allocations: list[SharedAttributionAllocation],
    ) -> list[ExperimentResultLink]:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            for link in links:
                cursor.execute(
                    """
                    INSERT INTO experiment_result_links (
                        id,
                        experiment_no,
                        entry_no,
                        ledger_type,
                        entry_source_type,
                        entry_source_id,
                        link_source,
                        linked_by,
                        linked_at,
                        shared_group_ref,
                        shared_attribution_status,
                        include_in_formal_aggregation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        link.experiment_no,
                        link.entry_no,
                        link.ledger_type,
                        link.entry_source_type,
                        link.entry_source_id,
                        link.link_source.value,
                        link.linked_by,
                        _to_iso(link.linked_at),
                        link.shared_group_ref,
                        link.shared_attribution_status.value,
                        1 if link.include_in_formal_aggregation else 0,
                    ),
                )
            for allocation in allocations:
                cursor.execute(
                    """
                    INSERT INTO shared_attribution_allocations (
                        id,
                        share_group_ref,
                        subject_type,
                        subject_id,
                        allocation_percentage,
                        created_by,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        allocation.share_group_ref,
                        allocation.subject_type,
                        allocation.subject_id,
                        allocation.allocation_percentage,
                        links[0].linked_by,
                        _to_iso(links[0].linked_at),
                    ),
                )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.list_result_links_for_entry(links[0].entry_no)

    def apply_shared_attribution(
        self,
        *,
        entry_no: str,
        share_group_ref: str,
        status: SharedAttributionStatus,
        include_in_formal_aggregation: bool,
        links_to_create: list[ExperimentResultLink],
        allocations: list[SharedAttributionAllocation],
        updated_by: str,
        updated_at: datetime,
    ) -> list[ExperimentResultLink]:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            for link in links_to_create:
                cursor.execute(
                    """
                    INSERT INTO experiment_result_links (
                        id,
                        experiment_no,
                        entry_no,
                        ledger_type,
                        entry_source_type,
                        entry_source_id,
                        link_source,
                        linked_by,
                        linked_at,
                        shared_group_ref,
                        shared_attribution_status,
                        include_in_formal_aggregation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        link.experiment_no,
                        link.entry_no,
                        link.ledger_type,
                        link.entry_source_type,
                        link.entry_source_id,
                        link.link_source.value,
                        link.linked_by,
                        _to_iso(link.linked_at),
                        share_group_ref,
                        status.value,
                        1 if include_in_formal_aggregation else 0,
                    ),
                )
            cursor.execute(
                "DELETE FROM shared_attribution_allocations WHERE share_group_ref = ?",
                (share_group_ref,),
            )
            for allocation in allocations:
                cursor.execute(
                    """
                    INSERT INTO shared_attribution_allocations (
                        id,
                        share_group_ref,
                        subject_type,
                        subject_id,
                        allocation_percentage,
                        created_by,
                        created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        allocation.share_group_ref,
                        allocation.subject_type,
                        allocation.subject_id,
                        allocation.allocation_percentage,
                        updated_by,
                        _to_iso(updated_at),
                    ),
                )
            cursor.execute(
                """
                UPDATE experiment_result_links
                SET shared_group_ref = ?,
                    shared_attribution_status = ?,
                    include_in_formal_aggregation = ?
                WHERE entry_no = ?
                """,
                (
                    share_group_ref,
                    status.value,
                    1 if include_in_formal_aggregation else 0,
                    entry_no,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.list_result_links_for_entry(entry_no)

    def _list_allocations_for_group(self, share_group_ref: str | None) -> tuple[SharedAttributionAllocation, ...]:
        if share_group_ref is None:
            return ()
        rows = self.connection.execute(
            """
            SELECT * FROM shared_attribution_allocations
            WHERE share_group_ref = ?
            ORDER BY subject_type ASC, subject_id ASC
            """,
            (share_group_ref,),
        ).fetchall()
        return tuple(_row_to_allocation(row) for row in rows)

    def _insert_history(self, executor, experiment_no: str, entry: ExperimentTransitionEntry) -> None:
        executor.execute(
            """
            INSERT INTO experiment_transition_history (
                id,
                experiment_no,
                from_status,
                to_status,
                reason,
                changed_by,
                changed_at,
                blocked,
                blocking_reason,
                approval_ref,
                audit_ref,
                metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                experiment_no,
                entry.from_status.value,
                entry.to_status.value,
                entry.reason,
                entry.changed_by,
                _to_iso(entry.changed_at),
                1 if entry.blocked else 0,
                entry.blocking_reason,
                entry.approval_ref,
                entry.audit_ref,
                json.dumps(entry.metadata, sort_keys=True),
            ),
        )


def _row_to_experiment(row: sqlite3.Row) -> ExperimentRecord:
    return ExperimentRecord(
        id=row["id"],
        experiment_no=row["experiment_no"],
        hypothesis=row["hypothesis"],
        ceu_ref=row["ceu_ref"],
        strategy_card_ref=row["strategy_card_ref"],
        window_start=_from_iso(row["window_start"]),
        window_end=_from_iso(row["window_end"]),
        budget_limit=float(row["budget_limit"]),
        success_criteria=tuple(json.loads(row["success_criteria"])),
        failure_criteria=tuple(json.loads(row["failure_criteria"])),
        risk_level=RiskLevel(row["risk_level"]),
        approval_required=bool(row["approval_required"]),
        execution_result=row["execution_result"],
        critic_conclusion=row["critic_conclusion"],
        data_insufficient=bool(row["data_insufficient"]),
        status=ExperimentStatus(row["status"]),
        created_by=row["created_by"],
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
        last_transition_at=_from_iso(row["last_transition_at"]),
        last_transition_reason=row["last_transition_reason"],
        last_transition_by=row["last_transition_by"],
        terminal_reason=row["terminal_reason"],
        terminal_at=_from_iso(row["terminal_at"]) if row["terminal_at"] is not None else None,
        terminal_by=row["terminal_by"],
    )


def _row_to_transition(row: sqlite3.Row) -> ExperimentTransitionEntry:
    return ExperimentTransitionEntry(
        from_status=ExperimentStatus(row["from_status"]),
        to_status=ExperimentStatus(row["to_status"]),
        reason=row["reason"],
        changed_by=row["changed_by"],
        changed_at=_from_iso(row["changed_at"]),
        blocked=bool(row["blocked"]),
        blocking_reason=row["blocking_reason"],
        approval_ref=row["approval_ref"],
        audit_ref=row["audit_ref"],
        metadata=json.loads(row["metadata"]),
    )


def _row_to_result_link(
    row: sqlite3.Row,
    allocations: tuple[SharedAttributionAllocation, ...],
) -> ExperimentResultLink:
    return ExperimentResultLink(
        experiment_no=row["experiment_no"],
        entry_no=row["entry_no"],
        ledger_type=row["ledger_type"],
        entry_source_type=row["entry_source_type"],
        entry_source_id=row["entry_source_id"],
        link_source=ExperimentResultLinkSource(row["link_source"]),
        linked_by=row["linked_by"],
        linked_at=_from_iso(row["linked_at"]),
        shared_group_ref=row["shared_group_ref"],
        shared_attribution_status=SharedAttributionStatus(row["shared_attribution_status"]),
        include_in_formal_aggregation=bool(row["include_in_formal_aggregation"]),
        allocations=allocations,
    )


def _row_to_allocation(row: sqlite3.Row) -> SharedAttributionAllocation:
    return SharedAttributionAllocation(
        share_group_ref=row["share_group_ref"],
        subject_type=row["subject_type"],
        subject_id=row["subject_id"],
        allocation_percentage=float(row["allocation_percentage"]),
    )


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)