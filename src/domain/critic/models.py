from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class CriticSubjectType(str, Enum):
    EXPERIMENT = "experiment"


class CriticEvidenceStatus(str, Enum):
    SUFFICIENT = "sufficient"
    EVIDENCE_INSUFFICIENT = "evidence-insufficient"
    DATA_INSUFFICIENT = "data-insufficient"
    UNSUPPORTED_SCOPE = "unsupported-scope"


class CriticRecommendation(str, Enum):
    PROMOTE = "promote"
    RETAIN = "retain"
    WATCH = "watch"
    FREEZE = "freeze"
    RETIRE = "retire"


@dataclass(frozen=True)
class CriticDimensionScore:
    dimension_key: str
    score: float
    summary: str


@dataclass(frozen=True)
class CriticWeightVersion:
    id: str
    version_no: str
    effective_month: str
    weight_payload: dict[str, float]
    change_reason: str
    expected_impact: str
    review_due_at: datetime
    approval_request_ref: str | None = None
    rolled_back_from_ref: str | None = None
    is_current: bool = True


@dataclass(frozen=True)
class CriticEvaluation:
    id: str
    evaluation_no: str
    subject_type: CriticSubjectType
    subject_id: str
    window_start: datetime
    window_end: datetime
    snapshot_ref: str | None
    weight_version_no: str
    dimension_scores: tuple[CriticDimensionScore, ...]
    total_score: float | None
    recommendation: CriticRecommendation | None
    evidence_status: CriticEvidenceStatus
    blocking_reason: str | None
    allow_formal_recommendation: bool
    evidence_summary: dict[str, Any] = field(default_factory=dict)
    generated_at: datetime | None = None
    generated_by: str = "system"
