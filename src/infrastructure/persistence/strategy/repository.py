from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from src.domain.strategy.models import (
    StrategyCardDraft,
    StrategyCardEvidence,
    StrategyCardRecord,
    StrategyCardStatus,
    StrategyTransitionEntry,
)
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class StrategyCardRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        LedgerRepository(self.connection).initialize_schema()

    def create(self, draft: StrategyCardDraft) -> StrategyCardRecord:
        now = _utc_now()
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO strategy_card_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            card_no = f"STR-{sequence_id:04d}"
            card_id = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO strategy_cards (
                    id,
                    card_no,
                    track,
                    platforms,
                    frontstage_roles,
                    content_format,
                    revenue_path,
                    known_risks,
                    latest_result_evidence,
                    status,
                    created_by,
                    created_at,
                    updated_at,
                    last_transition_at,
                    last_transition_reason,
                    last_transition_basis,
                    last_transition_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    card_id,
                    card_no,
                    draft.track,
                    json.dumps(list(draft.platforms), sort_keys=True),
                    json.dumps(list(draft.frontstage_roles), sort_keys=True),
                    draft.content_format,
                    draft.revenue_path,
                    json.dumps(list(draft.known_risks), sort_keys=True),
                    _evidence_to_json(draft.latest_result_evidence),
                    draft.status.value,
                    draft.created_by,
                    _to_iso(now),
                    _to_iso(now),
                    _to_iso(now),
                    draft.last_transition_reason,
                    _evidence_to_json(draft.last_transition_basis),
                    draft.last_transition_by,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_card_no(card_no)

    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        row = self.connection.execute(
            "SELECT * FROM strategy_cards WHERE card_no = ?",
            (card_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"strategy card not found: {card_no}")
        return _row_to_card(row)

    def update(self, card_no: str, **changes: Any) -> StrategyCardRecord:
        current = self.get_by_card_no(card_no)
        fields = {
            "track": current.track,
            "platforms": current.platforms,
            "frontstage_roles": current.frontstage_roles,
            "content_format": current.content_format,
            "revenue_path": current.revenue_path,
            "known_risks": current.known_risks,
            "latest_result_evidence": current.latest_result_evidence,
            "status": current.status,
            "updated_at": current.updated_at,
            "last_transition_at": current.last_transition_at,
            "last_transition_reason": current.last_transition_reason,
            "last_transition_basis": current.last_transition_basis,
            "last_transition_by": current.last_transition_by,
        }
        fields.update(changes)
        status = fields["status"]
        if not isinstance(status, StrategyCardStatus):
            raise TypeError("status must be StrategyCardStatus")
        self.connection.execute(
            """
            UPDATE strategy_cards
            SET track = ?,
                platforms = ?,
                frontstage_roles = ?,
                content_format = ?,
                revenue_path = ?,
                known_risks = ?,
                latest_result_evidence = ?,
                status = ?,
                updated_at = ?,
                last_transition_at = ?,
                last_transition_reason = ?,
                last_transition_basis = ?,
                last_transition_by = ?
            WHERE card_no = ?
            """,
            (
                fields["track"],
                json.dumps(list(fields["platforms"]), sort_keys=True),
                json.dumps(list(fields["frontstage_roles"]), sort_keys=True),
                fields["content_format"],
                fields["revenue_path"],
                json.dumps(list(fields["known_risks"]), sort_keys=True),
                _evidence_to_json(fields["latest_result_evidence"]),
                status.value,
                _to_iso(fields["updated_at"]),
                _to_iso(fields["last_transition_at"]),
                fields["last_transition_reason"],
                _evidence_to_json(fields["last_transition_basis"]),
                fields["last_transition_by"],
                card_no,
            ),
        )
        self.connection.commit()
        return self.get_by_card_no(card_no)

    def append_history(self, card_no: str, entry: StrategyTransitionEntry) -> StrategyTransitionEntry:
        self.connection.execute(
            """
            INSERT INTO strategy_transition_history (
                id,
                card_no,
                from_status,
                to_status,
                reason,
                basis,
                changed_by,
                changed_at,
                blocked,
                blocking_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                card_no,
                entry.from_status.value,
                entry.to_status.value,
                entry.reason,
                _evidence_to_json(entry.basis),
                entry.changed_by,
                _to_iso(entry.changed_at),
                1 if entry.blocked else 0,
                entry.blocking_reason,
            ),
        )
        self.connection.commit()
        return entry

    def transition_with_history(
        self,
        card_no: str,
        *,
        entry: StrategyTransitionEntry,
        status: StrategyCardStatus,
        latest_result_evidence: StrategyCardEvidence | None,
        updated_at: datetime,
        last_transition_at: datetime,
        last_transition_reason: str,
        last_transition_basis: StrategyCardEvidence | None,
        last_transition_by: str,
    ) -> tuple[StrategyCardRecord, StrategyTransitionEntry]:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute(
                """
                INSERT INTO strategy_transition_history (
                    id,
                    card_no,
                    from_status,
                    to_status,
                    reason,
                    basis,
                    changed_by,
                    changed_at,
                    blocked,
                    blocking_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    card_no,
                    entry.from_status.value,
                    entry.to_status.value,
                    entry.reason,
                    _evidence_to_json(entry.basis),
                    entry.changed_by,
                    _to_iso(entry.changed_at),
                    1 if entry.blocked else 0,
                    entry.blocking_reason,
                ),
            )
            cursor.execute(
                """
                UPDATE strategy_cards
                SET status = ?,
                    latest_result_evidence = ?,
                    updated_at = ?,
                    last_transition_at = ?,
                    last_transition_reason = ?,
                    last_transition_basis = ?,
                    last_transition_by = ?
                WHERE card_no = ?
                """,
                (
                    status.value,
                    _evidence_to_json(latest_result_evidence),
                    _to_iso(updated_at),
                    _to_iso(last_transition_at),
                    last_transition_reason,
                    _evidence_to_json(last_transition_basis),
                    last_transition_by,
                    card_no,
                ),
            )
            if cursor.rowcount != 1:
                raise LookupError(f"strategy card not found: {card_no}")
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_card_no(card_no), entry

    def list_history(self, card_no: str) -> list[StrategyTransitionEntry]:
        rows = self.connection.execute(
            "SELECT * FROM strategy_transition_history WHERE card_no = ? ORDER BY changed_at ASC, rowid ASC",
            (card_no,),
        ).fetchall()
        return [_row_to_history(row) for row in rows]

    def list_by_statuses(self, statuses: tuple[StrategyCardStatus, ...]) -> list[StrategyCardRecord]:
        rows = self.connection.execute(
            f"SELECT * FROM strategy_cards WHERE status IN ({','.join('?' for _ in statuses)}) ORDER BY card_no ASC",
            tuple(status.value for status in statuses),
        ).fetchall()
        return [_row_to_card(row) for row in rows]

    def list_all(self) -> list[StrategyCardRecord]:
        rows = self.connection.execute("SELECT * FROM strategy_cards ORDER BY card_no ASC").fetchall()
        return [_row_to_card(row) for row in rows]


def _row_to_card(row: sqlite3.Row) -> StrategyCardRecord:
    return StrategyCardRecord(
        id=row["id"],
        card_no=row["card_no"],
        track=row["track"],
        platforms=tuple(json.loads(row["platforms"])),
        frontstage_roles=tuple(json.loads(row["frontstage_roles"])),
        content_format=row["content_format"],
        revenue_path=row["revenue_path"],
        known_risks=tuple(json.loads(row["known_risks"])),
        latest_result_evidence=_json_to_evidence(row["latest_result_evidence"]),
        status=StrategyCardStatus(row["status"]),
        created_by=row["created_by"],
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
        last_transition_at=_from_iso(row["last_transition_at"]),
        last_transition_reason=row["last_transition_reason"],
        last_transition_basis=_json_to_evidence(row["last_transition_basis"]),
        last_transition_by=row["last_transition_by"],
    )


def _row_to_history(row: sqlite3.Row) -> StrategyTransitionEntry:
    return StrategyTransitionEntry(
        from_status=StrategyCardStatus(row["from_status"]),
        to_status=StrategyCardStatus(row["to_status"]),
        reason=row["reason"],
        basis=_json_to_evidence(row["basis"]),
        changed_by=row["changed_by"],
        changed_at=_from_iso(row["changed_at"]),
        blocked=bool(row["blocked"]),
        blocking_reason=row["blocking_reason"],
    )


def _evidence_to_json(evidence: StrategyCardEvidence | None) -> str | None:
    if evidence is None:
        return None
    return json.dumps(
        {
            "source_type": evidence.source_type,
            "source_ref": evidence.source_ref,
            "summary": evidence.summary,
            "thirty_day_win_rate": evidence.thirty_day_win_rate,
            "thirty_day_profit_contribution": evidence.thirty_day_profit_contribution,
        },
        sort_keys=True,
    )


def _json_to_evidence(value: str | None) -> StrategyCardEvidence | None:
    if value is None:
        return None
    parsed = json.loads(value)
    return StrategyCardEvidence(
        source_type=parsed["source_type"],
        source_ref=parsed["source_ref"],
        summary=parsed["summary"],
        thirty_day_win_rate=parsed.get("thirty_day_win_rate"),
        thirty_day_profit_contribution=parsed.get("thirty_day_profit_contribution"),
    )


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)