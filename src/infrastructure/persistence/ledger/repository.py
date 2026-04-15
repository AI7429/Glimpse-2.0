from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.domain.ledger.models import LedgerEntry, LedgerEntryDraft
from src.domain.ledger.validators import validate_ledger_entry


MIGRATION_FILE = (
    Path(__file__).resolve().parents[1] / "migrations" / "0001_create_ledger_entries.sql"
)
IMMUTABLE_AUDIT_FIELDS = {"created_by", "occurred_at", "source_type", "source_id"}


class LedgerRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        sql = MIGRATION_FILE.read_text(encoding="utf-8")
        self.connection.executescript(sql)
        self.connection.commit()

    def create_entry(self, draft: LedgerEntryDraft) -> LedgerEntry:
        normalized = validate_ledger_entry(draft)
        now = datetime.now(timezone.utc)

        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO ledger_entry_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            entry_no = f"LED-{sequence_id:06d}"
            entry_id = str(uuid.uuid4())

            cursor.execute(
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
                    entry_id,
                    entry_no,
                    normalized.ledger_type,
                    _to_iso(normalized.occurred_at),
                    normalized.source_type,
                    normalized.source_id,
                    json.dumps(normalized.payload, sort_keys=True),
                    normalized.created_by,
                    _to_iso(now),
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_entry_no(entry_no)

    def get_by_entry_no(self, entry_no: str) -> LedgerEntry:
        row = self.connection.execute(
            "SELECT * FROM ledger_entries WHERE entry_no = ?",
            (entry_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"entry not found: {entry_no}")
        return _row_to_entry(row)

    def list_by_source_id(self, source_id: str) -> list[LedgerEntry]:
        rows = self.connection.execute(
            "SELECT * FROM ledger_entries WHERE source_id = ? ORDER BY occurred_at ASC, entry_no ASC",
            (source_id,),
        ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def list_by_occurred_at_window(
        self,
        occurred_at_from: datetime,
        occurred_at_to: datetime,
    ) -> list[LedgerEntry]:
        rows = self.connection.execute(
            """
            SELECT * FROM ledger_entries
            WHERE occurred_at >= ? AND occurred_at <= ?
            ORDER BY occurred_at ASC, entry_no ASC
            """,
            (_to_iso(occurred_at_from), _to_iso(occurred_at_to)),
        ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def update_payload(
        self,
        entry_no: str,
        payload: dict[str, Any],
        audit_changes: dict[str, Any] | None = None,
    ) -> LedgerEntry:
        if audit_changes:
            immutable_attempts = IMMUTABLE_AUDIT_FIELDS.intersection(audit_changes.keys())
            if immutable_attempts:
                raise ValueError(
                    "audit fields cannot be changed through payload updates: "
                    + ", ".join(sorted(immutable_attempts))
                )

        current = self.get_by_entry_no(entry_no)
        validate_ledger_entry(
            LedgerEntryDraft(
                ledger_type=current.ledger_type,
                occurred_at=current.occurred_at,
                source_type=current.source_type,
                source_id=current.source_id,
                created_by=current.created_by,
                payload=payload,
            )
        )
        self.connection.execute(
            "UPDATE ledger_entries SET payload = ? WHERE entry_no = ?",
            (json.dumps(payload, sort_keys=True), entry_no),
        )
        self.connection.commit()
        return self.get_by_entry_no(entry_no)


def _row_to_entry(row: sqlite3.Row) -> LedgerEntry:
    return LedgerEntry(
        id=row["id"],
        entry_no=row["entry_no"],
        ledger_type=row["ledger_type"],
        occurred_at=_from_iso(row["occurred_at"]),
        source_type=row["source_type"],
        source_id=row["source_id"],
        created_by=row["created_by"],
        payload=json.loads(row["payload"]),
        created_at=_from_iso(row["created_at"]),
    )


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)