from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from src.domain.ceu.models import CEUDraft, CEUGovernanceSnapshot, CEURecord, CEUStrategyAssociation, CEUStatus
from src.domain.strategy.models import StrategyCardStatus
from src.infrastructure.persistence.ledger.repository import LedgerRepository


class CEURepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        LedgerRepository(self.connection).initialize_schema()

    def create(self, draft: CEUDraft) -> CEURecord:
        now = _utc_now()
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO ceu_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            ceu_no = f"CEU-{sequence_id:04d}"
            ceu_id = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO ceu_records (
                    id,
                    ceu_no,
                    hypothesis,
                    parent_asset_ref,
                    target_frontstage,
                    platform_variants,
                    relationship_summary,
                    owner,
                    created_by,
                    status,
                    responsible_party,
                    missing_items,
                    review_due_at,
                    governance_status,
                    governance_priority,
                    retry_blocked,
                    escalated_at,
                    escalation_reason,
                    created_at,
                    updated_at,
                    last_status_change_at,
                    last_status_change_reason,
                    last_status_changed_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ceu_id,
                    ceu_no,
                    draft.hypothesis,
                    draft.parent_asset_ref,
                    draft.target_frontstage,
                    json.dumps(list(draft.platform_variants), sort_keys=True),
                    json.dumps(draft.relationship_summary, sort_keys=True),
                    draft.owner,
                    draft.created_by,
                    draft.status.value,
                    draft.governance.responsible_party,
                    json.dumps(list(draft.governance.missing_items), sort_keys=True),
                    _to_iso(draft.governance.review_due_at),
                    draft.governance.governance_status,
                    draft.governance.governance_priority,
                    1 if draft.governance.retry_blocked else 0,
                    _to_iso(draft.governance.escalated_at),
                    draft.governance.escalation_reason,
                    _to_iso(now),
                    _to_iso(now),
                    _to_iso(now),
                    draft.last_status_change_reason,
                    draft.last_status_changed_by,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_by_ceu_no(ceu_no)

    def get_by_ceu_no(self, ceu_no: str) -> CEURecord:
        row = self.connection.execute(
            "SELECT * FROM ceu_records WHERE ceu_no = ?",
            (ceu_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"ceu not found: {ceu_no}")
        return _row_to_ceu(row)

    def update(self, ceu_no: str, **changes: Any) -> CEURecord:
        current = self.get_by_ceu_no(ceu_no)
        fields = {
            "hypothesis": current.hypothesis,
            "parent_asset_ref": current.parent_asset_ref,
            "target_frontstage": current.target_frontstage,
            "platform_variants": current.platform_variants,
            "relationship_summary": current.relationship_summary,
            "owner": current.owner,
            "status": current.status,
            "governance": current.governance,
            "updated_at": current.updated_at,
            "last_status_change_at": current.last_status_change_at,
            "last_status_change_reason": current.last_status_change_reason,
            "last_status_changed_by": current.last_status_changed_by,
        }
        fields.update(changes)
        governance = fields["governance"]
        if not isinstance(governance, CEUGovernanceSnapshot):
            raise TypeError("governance must be CEUGovernanceSnapshot")
        status = fields["status"]
        if not isinstance(status, CEUStatus):
            raise TypeError("status must be CEUStatus")
        self.connection.execute(
            """
            UPDATE ceu_records
            SET hypothesis = ?,
                parent_asset_ref = ?,
                target_frontstage = ?,
                platform_variants = ?,
                relationship_summary = ?,
                owner = ?,
                status = ?,
                responsible_party = ?,
                missing_items = ?,
                review_due_at = ?,
                governance_status = ?,
                governance_priority = ?,
                retry_blocked = ?,
                escalated_at = ?,
                escalation_reason = ?,
                updated_at = ?,
                last_status_change_at = ?,
                last_status_change_reason = ?,
                last_status_changed_by = ?
            WHERE ceu_no = ?
            """,
            (
                fields["hypothesis"],
                fields["parent_asset_ref"],
                fields["target_frontstage"],
                json.dumps(list(fields["platform_variants"]), sort_keys=True),
                json.dumps(fields["relationship_summary"], sort_keys=True),
                fields["owner"],
                status.value,
                governance.responsible_party,
                json.dumps(list(governance.missing_items), sort_keys=True),
                _to_iso(governance.review_due_at),
                governance.governance_status,
                governance.governance_priority,
                1 if governance.retry_blocked else 0,
                _to_iso(governance.escalated_at),
                governance.escalation_reason,
                _to_iso(fields["updated_at"]),
                _to_iso(fields["last_status_change_at"]),
                fields["last_status_change_reason"],
                fields["last_status_changed_by"],
                ceu_no,
            ),
        )
        self.connection.commit()
        return self.get_by_ceu_no(ceu_no)

    def list_by_statuses(self, statuses: tuple[CEUStatus, ...]) -> list[CEURecord]:
        rows = self.connection.execute(
            f"SELECT * FROM ceu_records WHERE status IN ({','.join('?' for _ in statuses)}) ORDER BY ceu_no ASC",
            tuple(status.value for status in statuses),
        ).fetchall()
        return [_row_to_ceu(row) for row in rows]

    def list_all(self) -> list[CEURecord]:
        rows = self.connection.execute("SELECT * FROM ceu_records ORDER BY ceu_no ASC").fetchall()
        return [_row_to_ceu(row) for row in rows]

    def associate(
        self,
        ceu_no: str,
        strategy_card_no: str,
        *,
        associated_by: str,
        association_reason: str,
    ) -> CEUStrategyAssociation:
        now = _utc_now()
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            existing = cursor.execute(
                """
                SELECT * FROM ceu_strategy_associations
                WHERE ceu_no = ? AND strategy_card_no = ?
                """,
                (ceu_no, strategy_card_no),
            ).fetchone()
            if existing is None:
                cursor.execute(
                    """
                    INSERT INTO ceu_strategy_associations (
                        id,
                        ceu_no,
                        strategy_card_no,
                        associated_by,
                        associated_at,
                        association_reason
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        ceu_no,
                        strategy_card_no,
                        associated_by,
                        _to_iso(now),
                        association_reason,
                    ),
                )
            self._sync_relationship_summary_in_transaction(cursor, ceu_no)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.list_by_ceu(ceu_no)[-1 if existing is None else self._index_for_association(ceu_no, strategy_card_no)]

    def remove(self, ceu_no: str, strategy_card_no: str) -> None:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute(
                "DELETE FROM ceu_strategy_associations WHERE ceu_no = ? AND strategy_card_no = ?",
                (ceu_no, strategy_card_no),
            )
            self._sync_relationship_summary_in_transaction(cursor, ceu_no)
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    def list_by_ceu(self, ceu_no: str) -> list[CEUStrategyAssociation]:
        rows = self.connection.execute(
            """
            SELECT * FROM ceu_strategy_associations
            WHERE ceu_no = ?
            ORDER BY associated_at ASC, strategy_card_no ASC
            """,
            (ceu_no,),
        ).fetchall()
        return [_row_to_association(row) for row in rows]

    def list_by_strategy_card(self, strategy_card_no: str) -> list[CEUStrategyAssociation]:
        rows = self.connection.execute(
            """
            SELECT * FROM ceu_strategy_associations
            WHERE strategy_card_no = ?
            ORDER BY associated_at ASC, ceu_no ASC
            """,
            (strategy_card_no,),
        ).fetchall()
        return [_row_to_association(row) for row in rows]

    def has_valid_association(self, ceu_no: str) -> bool:
        row = self.connection.execute(
            """
            SELECT 1
            FROM ceu_strategy_associations AS assoc
            JOIN strategy_cards AS card ON card.card_no = assoc.strategy_card_no
            WHERE assoc.ceu_no = ?
              AND card.status != ?
            LIMIT 1
            """,
            (ceu_no, StrategyCardStatus.RETIRED.value),
        ).fetchone()
        return row is not None

    def _sync_relationship_summary_in_transaction(self, cursor: sqlite3.Cursor, ceu_no: str) -> None:
        ceu = cursor.execute(
            "SELECT relationship_summary FROM ceu_records WHERE ceu_no = ?",
            (ceu_no,),
        ).fetchone()
        if ceu is None:
            raise LookupError(f"ceu not found: {ceu_no}")
        refs = [
            row["strategy_card_no"]
            for row in cursor.execute(
                """
                SELECT strategy_card_no
                FROM ceu_strategy_associations
                WHERE ceu_no = ?
                ORDER BY associated_at ASC, strategy_card_no ASC
                """,
                (ceu_no,),
            ).fetchall()
        ]
        summary = dict(json.loads(ceu["relationship_summary"]))
        summary["strategy_card_refs"] = refs
        summary["strategy_card_count"] = len(refs)
        cursor.execute(
            "UPDATE ceu_records SET relationship_summary = ?, updated_at = ? WHERE ceu_no = ?",
            (json.dumps(summary, sort_keys=True), _to_iso(_utc_now()), ceu_no),
        )

    def _index_for_association(self, ceu_no: str, strategy_card_no: str) -> int:
        rows = self.list_by_ceu(ceu_no)
        for index, row in enumerate(rows):
            if row.strategy_card_no == strategy_card_no:
                return index
        raise LookupError(f"association not found: {ceu_no} -> {strategy_card_no}")


def _row_to_ceu(row: sqlite3.Row) -> CEURecord:
    return CEURecord(
        id=row["id"],
        ceu_no=row["ceu_no"],
        hypothesis=row["hypothesis"],
        parent_asset_ref=row["parent_asset_ref"],
        target_frontstage=row["target_frontstage"],
        platform_variants=tuple(json.loads(row["platform_variants"])),
        relationship_summary=json.loads(row["relationship_summary"]),
        owner=row["owner"],
        created_by=row["created_by"],
        status=CEUStatus(row["status"]),
        governance=CEUGovernanceSnapshot(
            responsible_party=row["responsible_party"],
            missing_items=tuple(json.loads(row["missing_items"] or "[]")),
            review_due_at=_from_iso(row["review_due_at"]),
            governance_status=row["governance_status"],
            governance_priority=row["governance_priority"],
            retry_blocked=bool(row["retry_blocked"]),
            escalated_at=_from_iso(row["escalated_at"]),
            escalation_reason=row["escalation_reason"],
        ),
        created_at=_from_iso(row["created_at"]),
        updated_at=_from_iso(row["updated_at"]),
        last_status_change_at=_from_iso(row["last_status_change_at"]),
        last_status_change_reason=row["last_status_change_reason"],
        last_status_changed_by=row["last_status_changed_by"],
    )


def _row_to_association(row: sqlite3.Row) -> CEUStrategyAssociation:
    return CEUStrategyAssociation(
        ceu_no=row["ceu_no"],
        strategy_card_no=row["strategy_card_no"],
        associated_by=row["associated_by"],
        associated_at=_from_iso(row["associated_at"]),
        association_reason=row["association_reason"],
    )


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def _from_iso(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)