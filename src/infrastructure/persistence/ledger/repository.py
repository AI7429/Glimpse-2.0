from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.domain.ledger.models import LedgerEntry, LedgerEntryDetail, LedgerEntryDraft
from src.domain.ledger.validators import validate_ledger_entry


MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
IMMUTABLE_AUDIT_FIELDS = {"created_by", "occurred_at", "source_type", "source_id"}


class LedgerRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        self._ensure_migration_tracking_table()
        for migration_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            migration_name = migration_file.name
            if self._has_recorded_migration(migration_name):
                continue
            if migration_name == "0002_add_ledger_intake_metadata.sql":
                self._apply_intake_metadata_migration()
                self._record_migration(migration_name)
                continue

            sql = migration_file.read_text(encoding="utf-8")
            self.connection.executescript(sql)
            self._record_migration(migration_name)
        self.connection.commit()

    def _ensure_migration_tracking_table(self) -> None:
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                name TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )

    def _has_recorded_migration(self, migration_name: str) -> bool:
        row = self.connection.execute(
            "SELECT 1 FROM schema_migrations WHERE name = ?",
            (migration_name,),
        ).fetchone()
        return row is not None

    def _record_migration(self, migration_name: str) -> None:
        self.connection.execute(
            "INSERT OR IGNORE INTO schema_migrations (name, applied_at) VALUES (?, ?)",
            (migration_name, _to_iso(datetime.now(timezone.utc))),
        )

    def _apply_intake_metadata_migration(self) -> None:
        if not _table_exists(self.connection, "ledger_entries"):
            raise sqlite3.OperationalError(
                "ledger_entries table must exist before applying intake metadata migration"
            )

        _execute_statements(self.connection, _migration_statements_for_missing_columns(self.connection))
        _execute_statements(self.connection, _migration_statements_for_missing_indexes(self.connection))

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
                    source_metadata,
                    duplicate_status,
                    include_in_aggregation,
                    duplicate_group_id,
                    duplicate_note,
                    duplicate_signature,
                    idempotency_key,
                    created_by,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    entry_no,
                    normalized.ledger_type,
                    _to_iso(normalized.occurred_at),
                    normalized.source_type,
                    normalized.source_id,
                    json.dumps(normalized.payload, sort_keys=True),
                    json.dumps(normalized.source_metadata, sort_keys=True),
                    normalized.duplicate_status,
                    1 if normalized.include_in_aggregation else 0,
                    normalized.duplicate_group_id,
                    normalized.duplicate_note,
                    normalized.duplicate_signature,
                    normalized.idempotency_key,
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

    def list_operating_entries_for_window(
        self,
        window_start: datetime,
        window_end: datetime,
        source_id: str | None = None,
    ) -> list[LedgerEntry]:
        parameters: list[Any] = [_to_iso(window_start), _to_iso(window_end)]
        query = """
            SELECT * FROM ledger_entries
            WHERE ledger_type = 'operating'
              AND include_in_aggregation = 1
              AND occurred_at >= ?
              AND occurred_at <= ?
        """
        if source_id is not None:
            query += " AND source_id = ?"
            parameters.append(source_id)
        query += " ORDER BY occurred_at ASC, entry_no ASC"

        rows = self.connection.execute(query, tuple(parameters)).fetchall()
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

    def list_manual_duplicates(self, ledger_type: str, duplicate_signature: str) -> list[LedgerEntry]:
        rows = self.connection.execute(
            """
            SELECT * FROM ledger_entries
            WHERE ledger_type = ?
              AND source_type = 'manual'
              AND duplicate_signature = ?
              AND include_in_aggregation = 1
            ORDER BY occurred_at ASC, entry_no ASC
            """,
            (ledger_type, duplicate_signature),
        ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def find_by_idempotency_key(self, idempotency_key: str) -> LedgerEntry | None:
        row = self.connection.execute(
            "SELECT * FROM ledger_entries WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if row is None:
            return None
        return _row_to_entry(row)

    def get_entry_detail(self, entry_no: str) -> LedgerEntryDetail:
        row = self.connection.execute(
            "SELECT * FROM ledger_entries WHERE entry_no = ?",
            (entry_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"entry not found: {entry_no}")
        source_metadata = json.loads(row["source_metadata"])
        return LedgerEntryDetail(
            entry_no=row["entry_no"],
            ledger_type=row["ledger_type"],
            source_type=row["source_type"],
            source_id=row["source_id"],
            created_by=row["created_by"],
            occurred_at=_from_iso(row["occurred_at"]),
            recorded_at=_from_iso(row["created_at"]),
            adapter_id=source_metadata.get("adapter_id"),
            source_event_id=source_metadata.get("source_event_id"),
            source_batch_id=source_metadata.get("source_batch_id"),
            original_source_summary=source_metadata.get("original_source_summary"),
            duplicate_status=row["duplicate_status"],
            include_in_aggregation=bool(row["include_in_aggregation"]),
            duplicate_group_id=row["duplicate_group_id"],
            duplicate_note=row["duplicate_note"],
        )

    def list_for_aggregation(self) -> list[LedgerEntry]:
        rows = self.connection.execute(
            "SELECT * FROM ledger_entries WHERE include_in_aggregation = 1 ORDER BY occurred_at ASC, entry_no ASC"
        ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def list_all(self) -> list[LedgerEntry]:
        rows = self.connection.execute(
            "SELECT * FROM ledger_entries ORDER BY occurred_at ASC, entry_no ASC"
        ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def count_entries(self) -> int:
        row = self.connection.execute("SELECT COUNT(*) AS count FROM ledger_entries").fetchone()
        return int(row["count"])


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
        source_metadata=json.loads(row["source_metadata"]),
        duplicate_status=row["duplicate_status"],
        include_in_aggregation=bool(row["include_in_aggregation"]),
        duplicate_group_id=row["duplicate_group_id"],
        duplicate_note=row["duplicate_note"],
        duplicate_signature=row["duplicate_signature"],
        idempotency_key=row["idempotency_key"],
        created_at=_from_iso(row["created_at"]),
    )


def _to_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _column_exists(connection: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row["name"] == column_name for row in rows)


def _index_exists(connection: sqlite3.Connection, index_name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?",
        (index_name,),
    ).fetchone()
    return row is not None


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _migration_statements_for_missing_columns(connection: sqlite3.Connection) -> list[str]:
    statements: list[str] = []
    missing_column_statements = {
        "source_metadata": "ALTER TABLE ledger_entries ADD COLUMN source_metadata TEXT NOT NULL DEFAULT '{}'",
        "duplicate_status": (
            "ALTER TABLE ledger_entries ADD COLUMN duplicate_status TEXT NOT NULL DEFAULT 'normal' "
            "CHECK (duplicate_status IN ('normal', 'duplicate-retained', 'manual-note'))"
        ),
        "include_in_aggregation": (
            "ALTER TABLE ledger_entries ADD COLUMN include_in_aggregation INTEGER NOT NULL DEFAULT 1 "
            "CHECK (include_in_aggregation IN (0, 1))"
        ),
        "duplicate_group_id": "ALTER TABLE ledger_entries ADD COLUMN duplicate_group_id TEXT",
        "duplicate_note": "ALTER TABLE ledger_entries ADD COLUMN duplicate_note TEXT",
        "duplicate_signature": "ALTER TABLE ledger_entries ADD COLUMN duplicate_signature TEXT",
        "idempotency_key": "ALTER TABLE ledger_entries ADD COLUMN idempotency_key TEXT",
    }
    for column_name, statement in missing_column_statements.items():
        if not _column_exists(connection, "ledger_entries", column_name):
            statements.append(statement)
    return statements


def _migration_statements_for_missing_indexes(connection: sqlite3.Connection) -> list[str]:
    statements: list[str] = []
    if not _index_exists(connection, "idx_ledger_entries_duplicate_signature"):
        statements.append(
            "CREATE INDEX IF NOT EXISTS idx_ledger_entries_duplicate_signature "
            "ON ledger_entries (ledger_type, source_type, duplicate_signature, include_in_aggregation)"
        )
    if not _index_exists(connection, "idx_ledger_entries_idempotency_key"):
        statements.append(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_ledger_entries_idempotency_key "
            "ON ledger_entries (idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
    return statements


def _execute_statements(connection: sqlite3.Connection, statements: list[str]) -> None:
    for statement in statements:
        connection.execute(statement)

