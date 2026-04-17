from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class SnapshotSubjectType(str, Enum):
    EXPERIMENT = "experiment"


@dataclass(frozen=True)
class StateSnapshot:
    id: str
    snapshot_no: str
    subject_type: SnapshotSubjectType
    subject_id: str
    window_start: datetime
    window_end: datetime
    platform_role_state: str
    track_maturity: str
    pattern_effectiveness: str
    risk_health: str
    frontstage_priority: str
    input_summary: dict[str, Any] = field(default_factory=dict)
    evidence_complete: bool = True
    incomplete_reason: str | None = None
    missing_sources: tuple[str, ...] = ()
    include_in_formal_decision: bool = True
    generated_at: datetime | None = None
    generated_by: str = "system"


@dataclass(frozen=True)
class StateSnapshotFormalUseCheck:
    allowed: bool
    blocking_reason: str | None
    snapshot: StateSnapshot
