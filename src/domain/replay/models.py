from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class ReplaySubjectType(str, Enum):
    EXPERIMENT = "experiment"
    STRATEGY = "strategy"


class ReplayTrustState(str, Enum):
    AUDIT_READY = "audit-ready"
    QUALIFIED = "qualified"
    SEMANTIC_DEGRADED = "semantic-degraded"


@dataclass(frozen=True)
class ReplaySemanticMarker:
    code: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ReplayEvent:
    timestamp: datetime
    event_type: str
    title: str
    summary: str
    refs: dict[str, str] = field(default_factory=dict)
    semantic_markers: tuple[ReplaySemanticMarker, ...] = ()


@dataclass(frozen=True)
class ReplayDetail:
    subject_type: ReplaySubjectType
    subject_id: str
    window_start: datetime | None
    window_end: datetime | None
    final_state: str | None
    trust_state: ReplayTrustState
    semantic_markers: tuple[ReplaySemanticMarker, ...]
    events: tuple[ReplayEvent, ...]


@dataclass(frozen=True)
class ReplayComparisonRow:
    subject_id: str
    strategy_card_ref: str | None
    snapshot_ref: str | None
    evaluation_ref: str | None
    recommendation: str | None
    evidence_status: str | None
    blocking_reason: str | None
    decision_basis: dict[str, Any] = field(default_factory=dict)
    semantic_markers: tuple[ReplaySemanticMarker, ...] = ()


@dataclass(frozen=True)
class ReplayExportResult:
    trust_state: ReplayTrustState
    semantic_fields_supported: bool
    degraded_reason: str | None
    payload: dict[str, Any]