from __future__ import annotations

from dataclasses import dataclass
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
    created_at: datetime