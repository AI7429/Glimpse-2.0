from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime

from src.domain.critic.models import (
    CriticWeightVersionStatus,
    CriticDimensionScore,
    CriticEvaluation,
    CriticEvidenceStatus,
    CriticRecommendation,
    CriticSubjectType,
    CriticWeightVersion,
)
from src.infrastructure.persistence.state_snapshot.repository import StateSnapshotRepository


class CriticRepository:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        self.connection.row_factory = sqlite3.Row

    def initialize_schema(self) -> None:
        StateSnapshotRepository(self.connection).initialize_schema()

    def create_evaluation(self, draft: CriticEvaluation) -> CriticEvaluation:
        if draft.generated_at is None:
            raise ValueError("generated_at is required")
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN")
            cursor.execute("INSERT INTO critic_evaluation_sequence DEFAULT VALUES")
            sequence_id = cursor.lastrowid
            evaluation_no = f"EVA-{sequence_id:04d}"
            record = CriticEvaluation(
                id=str(uuid.uuid4()),
                evaluation_no=evaluation_no,
                subject_type=draft.subject_type,
                subject_id=draft.subject_id,
                window_start=draft.window_start,
                window_end=draft.window_end,
                snapshot_ref=draft.snapshot_ref,
                weight_version_no=draft.weight_version_no,
                dimension_scores=draft.dimension_scores,
                total_score=draft.total_score,
                recommendation=draft.recommendation,
                evidence_status=draft.evidence_status,
                blocking_reason=draft.blocking_reason,
                allow_formal_recommendation=draft.allow_formal_recommendation,
                evidence_summary=draft.evidence_summary,
                generated_at=draft.generated_at,
                generated_by=draft.generated_by,
            )
            cursor.execute(
                """
                INSERT INTO critic_evaluations (
                    id,
                    evaluation_no,
                    subject_type,
                    subject_id,
                    window_start,
                    window_end,
                    snapshot_ref,
                    weight_version_no,
                    dimension_scores,
                    total_score,
                    recommendation,
                    evidence_status,
                    blocking_reason,
                    allow_formal_recommendation,
                    evidence_summary,
                    generated_at,
                    generated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.evaluation_no,
                    record.subject_type.value,
                    record.subject_id,
                    _to_iso(record.window_start),
                    _to_iso(record.window_end),
                    record.snapshot_ref,
                    record.weight_version_no,
                    json.dumps([
                        {
                            "dimension_key": score.dimension_key,
                            "score": score.score,
                            "summary": score.summary,
                        }
                        for score in record.dimension_scores
                    ], sort_keys=True),
                    record.total_score,
                    record.recommendation.value if record.recommendation is not None else None,
                    record.evidence_status.value,
                    record.blocking_reason,
                    1 if record.allow_formal_recommendation else 0,
                    json.dumps(record.evidence_summary, sort_keys=True),
                    _to_iso(record.generated_at),
                    record.generated_by,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return record

    def get_by_evaluation_no(self, evaluation_no: str) -> CriticEvaluation:
        row = self.connection.execute(
            "SELECT * FROM critic_evaluations WHERE evaluation_no = ?",
            (evaluation_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"critic evaluation not found: {evaluation_no}")
        return _row_to_evaluation(row)

    def list_evaluations(
        self,
        *,
        subject_type: CriticSubjectType | str,
        subject_id: str,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> list[CriticEvaluation]:
        normalized_subject_type = _subject_type(subject_type)
        query = [
            "SELECT * FROM critic_evaluations WHERE subject_type = ? AND subject_id = ?"
        ]
        params: list[object] = [normalized_subject_type.value, subject_id]
        if window_start is not None:
            query.append("AND window_start >= ?")
            params.append(_to_iso(window_start))
        if window_end is not None:
            query.append("AND window_end <= ?")
            params.append(_to_iso(window_end))
        query.append("ORDER BY generated_at ASC, evaluation_no ASC")
        rows = self.connection.execute(" ".join(query), tuple(params)).fetchall()
        return [_row_to_evaluation(row) for row in rows]

    def get_current_weight_version(self) -> CriticWeightVersion:
        row = self.connection.execute(
            "SELECT * FROM critic_weight_versions WHERE is_current = 1 LIMIT 1"
        ).fetchone()
        if row is None:
            raise LookupError("current critic weight version not found")
        return _row_to_weight_version(row)

    def create_weight_version(self, draft: CriticWeightVersion) -> CriticWeightVersion:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            version_no = self._next_weight_version_no(cursor)
            record = CriticWeightVersion(
                id=str(uuid.uuid4()),
                version_no=version_no,
                effective_month=draft.effective_month,
                weight_payload=dict(draft.weight_payload),
                change_reason=draft.change_reason,
                expected_impact=draft.expected_impact,
                review_due_at=draft.review_due_at,
                approval_request_ref=draft.approval_request_ref,
                rolled_back_from_ref=draft.rolled_back_from_ref,
                is_current=draft.is_current,
                status=draft.status,
            )
            cursor.execute(
                """
                INSERT INTO critic_weight_versions (
                    id,
                    version_no,
                    effective_month,
                    weight_payload,
                    change_reason,
                    expected_impact,
                    review_due_at,
                    approval_request_ref,
                    rolled_back_from_ref,
                    is_current,
                    status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.version_no,
                    record.effective_month,
                    json.dumps(record.weight_payload, sort_keys=True),
                    record.change_reason,
                    record.expected_impact,
                    _to_iso(record.review_due_at),
                    record.approval_request_ref,
                    record.rolled_back_from_ref,
                    1 if record.is_current else 0,
                    record.status.value,
                ),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return record

    def get_weight_version_by_no(self, version_no: str) -> CriticWeightVersion:
        row = self.connection.execute(
            "SELECT * FROM critic_weight_versions WHERE version_no = ?",
            (version_no,),
        ).fetchone()
        if row is None:
            raise LookupError(f"critic weight version not found: {version_no}")
        return _row_to_weight_version(row)

    def list_weight_versions(self) -> list[CriticWeightVersion]:
        rows = self.connection.execute(
            "SELECT * FROM critic_weight_versions ORDER BY version_no ASC"
        ).fetchall()
        return [_row_to_weight_version(row) for row in rows]

    def update_weight_version_approval_request_ref(
        self,
        version_no: str,
        approval_request_ref: str,
    ) -> CriticWeightVersion:
        self.connection.execute(
            "UPDATE critic_weight_versions SET approval_request_ref = ? WHERE version_no = ?",
            (approval_request_ref, version_no),
        )
        self.connection.commit()
        return self.get_weight_version_by_no(version_no)

    def activate_weight_version(self, version_no: str) -> CriticWeightVersion:
        cursor = self.connection.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            row = cursor.execute(
                "SELECT * FROM critic_weight_versions WHERE version_no = ?",
                (version_no,),
            ).fetchone()
            if row is None:
                raise LookupError(f"critic weight version not found: {version_no}")
            cursor.execute(
                "UPDATE critic_weight_versions SET is_current = 0, status = ? WHERE is_current = 1 AND version_no != ?",
                (CriticWeightVersionStatus.SUPERSEDED.value, version_no),
            )
            cursor.execute(
                "UPDATE critic_weight_versions SET is_current = 1, status = ? WHERE version_no = ?",
                (CriticWeightVersionStatus.ACTIVE.value, version_no),
            )
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return self.get_weight_version_by_no(version_no)

    def get_previous_published_weight_version(self, version_no: str) -> CriticWeightVersion | None:
        row = self.connection.execute(
            """
            SELECT * FROM critic_weight_versions
            WHERE version_no != ? AND status != ?
            ORDER BY version_no DESC
            LIMIT 1
            """,
            (version_no, CriticWeightVersionStatus.PENDING_APPROVAL.value),
        ).fetchone()
        if row is None:
            return None
        return _row_to_weight_version(row)

    def _next_weight_version_no(self, cursor: sqlite3.Cursor) -> str:
        row = cursor.execute(
            "SELECT version_no FROM critic_weight_versions ORDER BY version_no DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return "WGT-0001"
        sequence_no = int(str(row["version_no"]).split("-")[-1]) + 1
        return f"WGT-{sequence_no:04d}"


def _row_to_evaluation(row: sqlite3.Row) -> CriticEvaluation:
    raw_dimension_scores = json.loads(row["dimension_scores"])
    recommendation = row["recommendation"]
    return CriticEvaluation(
        id=row["id"],
        evaluation_no=row["evaluation_no"],
        subject_type=CriticSubjectType(row["subject_type"]),
        subject_id=row["subject_id"],
        window_start=_from_iso(row["window_start"]),
        window_end=_from_iso(row["window_end"]),
        snapshot_ref=row["snapshot_ref"],
        weight_version_no=row["weight_version_no"],
        dimension_scores=tuple(
            CriticDimensionScore(
                dimension_key=item["dimension_key"],
                score=float(item["score"]),
                summary=item["summary"],
            )
            for item in raw_dimension_scores
        ),
        total_score=float(row["total_score"]) if row["total_score"] is not None else None,
        recommendation=CriticRecommendation(recommendation) if recommendation is not None else None,
        evidence_status=CriticEvidenceStatus(row["evidence_status"]),
        blocking_reason=row["blocking_reason"],
        allow_formal_recommendation=bool(row["allow_formal_recommendation"]),
        evidence_summary=json.loads(row["evidence_summary"]),
        generated_at=_from_iso(row["generated_at"]),
        generated_by=row["generated_by"],
    )


def _row_to_weight_version(row: sqlite3.Row) -> CriticWeightVersion:
    return CriticWeightVersion(
        id=row["id"],
        version_no=row["version_no"],
        effective_month=row["effective_month"],
        weight_payload=json.loads(row["weight_payload"]),
        change_reason=row["change_reason"],
        expected_impact=row["expected_impact"],
        review_due_at=_from_iso(row["review_due_at"]),
        approval_request_ref=row["approval_request_ref"],
        rolled_back_from_ref=row["rolled_back_from_ref"],
        is_current=bool(row["is_current"]),
        status=CriticWeightVersionStatus(row["status"]),
    )


def _subject_type(value: CriticSubjectType | str) -> CriticSubjectType:
    if isinstance(value, CriticSubjectType):
        return value
    return CriticSubjectType(str(value).strip())


def _to_iso(value: datetime) -> str:
    return value.isoformat()


def _from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)
