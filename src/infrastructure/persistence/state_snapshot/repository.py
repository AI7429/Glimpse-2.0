from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime

from src.domain.state_snapshot.models import (
    SnapshotSubjectType,
    StateSnapshot,
)
from src.infrastructure.persistence.experiment.repository import ExperimentRepository


class StateSnapshotRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        ExperimentRepository(self.connection).initialize_schema()

    def create_snapshot(self, draft: StateSnapshot) -> StateSnapshot:
        if draft.generated_at is None:
            raise ValueError("generated_at is required")
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO state_snapshot_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            snapshot_no = f"SSN-{sequence_id:04d}"
            record = StateSnapshot(
                id=str(uuid.uuid4()),
                snapshot_no=snapshot_no,
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                window_start=draft.window_start,
                window_end=draft.window_end,
                platform_role_state=draft.platform_role_state,
                track_maturity=draft.track_maturity,
                pattern_effectiveness=draft.pattern_effectiveness,
                risk_health=draft.risk_health,
                frontstage_priority=draft.frontstage_priority,
                input_summary=draft.input_summary,
                evidence_complete=draft.evidence_complete,
                incomplete_reason=draft.incomplete_reason,
                missing_sources=draft.missing_sources,
                include_in_formal_decision=draft.include_in_formal_decision,
                generated_at=draft.generated_at,
                generated_by=draft.generated_by,
            )
            cursor.execute(
                """
                INSERT INTO state_snapshots (
                    id,
                    snapshot_no,
                    subject_type,
                    subject_id,
                    window_start,
                    window_end,
                    platform_role_state,
                    track_maturity,
                    pattern_effectiveness,
                    risk_health,
                    frontstage_priority,
                    input_summary,
                    evidence_complete,
                    incomplete_reason,
                    missing_sources,
                    include_in_formal_decision,
                    generated_at,
                    generated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.snapshot_no,
                    record.subject_type.value,
                    record.subject_id,
                    _to_iso(record.window_start),
                    _to_iso(record.window_end),
                    record.platform_role_state,
                    record.track_maturity,
                    record.pattern_effectiveness,
                    record.risk_health,
                    record.frontstage_priority,
                    json.dumps(record.input_summary, sort_keys=True),
                    1 if record.evidence_complete else 0,
                    record.incomplete_reason,
                    json.dumps(list(record.missing_sources), sort_keys=True),
                    1 if record.include_in_formal_decision else 0,
                    _to_iso(record.generated_at),
                    record.generated_by,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return record

    def get_by_snapshot_no(self, snapshot_no: str) -> StateSnapshot:
        row = self.connection.execute(
            "SELECT * FROM state_snapshots WHERE snapshot_no = ?",
            (snapshot_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"state snapshot not found: {snapshot_no}")
        return _row_to_snapshot(row)

    def list_snapshots(
        self,
        *,
        subject_type: SnapshotSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> list[StateSnapshot]:
        normalized_subject_type = _subject_type(subject_type)
        query = [
            "SELECT * FROM state_snapshots WHERE subject_type = ? AND subject_id = ?"
        ]
        params: list[object] = [normalized_subject_type.value, subject_id]
        if window_start is not None:
            query.append("AND window_start >= ?")
            params.append(_to_iso(window_start))
        if window_end is not None:
            query.append("AND window_end <= ?")
            params.append(_to_iso(window_end))
        query.append("ORDER BY generated_at ASC, snapshot_no ASC")
        rows = self.connection.execute(" ".join(query), tuple(params)).fetchall()
        return [_row_to_snapshot(row) for row in rows]


def _row_to_snapshot(row: sqlite3.Row) -> StateSnapshot:
    return StateSnapshot(
        id=row["id"],
        snapshot_no=row["snapshot_no"],
        subject_type=SnapshotSubjectType(row["subject_type"]),
        subject_id=row["subject_id"],
        window_start=_from_iso(row["window_start"]),
        window_end=_from_iso(row["window_end"]),
        platform_role_state=row["platform_role_state"],
        track_maturity=row["track_maturity"],
        pattern_effectiveness=row["pattern_effectiveness"],
        risk_health=row["risk_health"],
        frontstage_priority=row["frontstage_priority"],
        input_summary=json.loads(row["input_summary"]),
        evidence_complete=bool(row["evidence_complete"]),
        incomplete_reason=row["incomplete_reason"],
        missing_sources=tuple(json.loads(row["missing_sources"])),
        include_in_formal_decision=bool(row["include_in_formal_decision"]),
        generated_at=_from_iso(row["generated_at"]),
        generated_by=row["generated_by"],
    )


def _subject_type(value: SnapshotSubjectType | str) -> SnapshotSubjectType:
    if isinstance(value, SnapshotSubjectType):
        return value
    return SnapshotSubjectType(str(value).strip())


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)
