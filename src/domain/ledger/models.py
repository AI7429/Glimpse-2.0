from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict


@dataclass(frozen=True)
class LedgerEntryDraft:
    ledger_type: str
    occurred_at: datetime
    source_type: str
    source_id: str
    created_by: str
    payload: Dict[str, Any]
    source_metadata: Dict[str, Any] = field(default_factory=dict)
    duplicate_status: str = "normal"
    include_in_aggregation: bool = True
    duplicate_group_id: str | None = None
    duplicate_note: str | None = None
    duplicate_signature: str | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True)
class LedgerEntry:
    id: str
    entry_no: str
    ledger_type: str
    occurred_at: datetime
    source_type: str
    source_id: str
    created_by: str
    payload: Dict[str, Any]
    source_metadata: Dict[str, Any]
    duplicate_status: str
    include_in_aggregation: bool
    duplicate_group_id: str | None
    duplicate_note: str | None
    duplicate_signature: str | None
    idempotency_key: str | None
    created_at: datetime


@dataclass(frozen=True)
class LedgerEntryDetail:
    entry_no: str
    ledger_type: str
    source_type: str
    source_id: str
    created_by: str
    occurred_at: datetime
    recorded_at: datetime
    adapter_id: str | None
    source_event_id: str | None
    source_batch_id: str | None
    original_source_summary: str | None
    duplicate_status: str
    include_in_aggregation: bool
    duplicate_group_id: str | None
    duplicate_note: str | None