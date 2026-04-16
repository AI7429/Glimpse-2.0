from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class StrategyCardStatus(str, Enum):
    OBSERVE = "observe"
    RETAIN = "retain"
    SCALE = "scale"
    FROZEN = "frozen"
    RETIRED = "retired"


@dataclass(frozen=True)
class StrategyCardEvidence:
    source_type: str
    source_ref: str
    summary: str
    thirty_day_win_rate: float | None = None
    thirty_day_profit_contribution: float | None = None


@dataclass(frozen=True)
class StrategyCardDraft:
    track: str
    platforms: tuple[str, ...]
    frontstage_roles: tuple[str, ...]
    content_format: str
    revenue_path: str
    known_risks: tuple[str, ...]
    latest_result_evidence: StrategyCardEvidence | None
    created_by: str
    status: StrategyCardStatus = StrategyCardStatus.OBSERVE
    last_transition_reason: str = "created"
    last_transition_basis: StrategyCardEvidence | None = None
    last_transition_by: str | None = None


@dataclass(frozen=True)
class StrategyCardRecord:
    id: str
    card_no: str
    track: str
    platforms: tuple[str, ...]
    frontstage_roles: tuple[str, ...]
    content_format: str
    revenue_path: str
    known_risks: tuple[str, ...]
    latest_result_evidence: StrategyCardEvidence | None
    status: StrategyCardStatus
    created_by: str
    created_at: datetime
    updated_at: datetime
    last_transition_at: datetime
    last_transition_reason: str
    last_transition_basis: StrategyCardEvidence | None
    last_transition_by: str | None


@dataclass(frozen=True)
class StrategyTransitionEntry:
    from_status: StrategyCardStatus
    to_status: StrategyCardStatus
    reason: str
    basis: StrategyCardEvidence | None
    changed_by: str
    changed_at: datetime
    blocked: bool
    blocking_reason: str | None = None


@dataclass(frozen=True)
class StrategyTransitionResult:
    card: StrategyCardRecord
    allowed: bool
    blocking_reason: str | None
    history_entry: StrategyTransitionEntry