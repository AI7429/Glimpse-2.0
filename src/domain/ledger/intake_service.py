from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from typing import Any, Protocol

from src.domain.ledger.models import LedgerEntry, LedgerEntryDraft
from src.domain.ledger.validators import LedgerValidationError, validate_ledger_entry


class DuplicateResolution(str, Enum):
    MERGE = "merge"
    ANNOTATE = "annotate"
    RETAIN = "retain"


class DuplicateConflictError(ValueError):
    def __init__(self, existing_entry_no: str) -> None:
        self.existing_entry_no = existing_entry_no
        self.allowed_resolutions = tuple(item.value for item in DuplicateResolution)
        super().__init__(
            "possible duplicate detected; resolution required: "
            + ", ".join(self.allowed_resolutions)
        )


class LedgerIntakeRepository(Protocol):
    def create_entry(self, draft: LedgerEntryDraft) -> LedgerEntry:
        ...

    def update_payload(self, entry_no: str, payload: dict[str, Any]) -> LedgerEntry:
        ...

    def list_manual_duplicates(self, ledger_type: str, duplicate_signature: str) -> list[LedgerEntry]:
        ...

    def find_by_idempotency_key(self, idempotency_key: str) -> LedgerEntry | None:
        ...


@dataclass(frozen=True)
class ManualLedgerIntakeRequest:
    ledger_type: str
    occurred_at: datetime
    source_id: str
    created_by: str
    payload: dict[str, Any]
    original_source_summary: str
    duplicate_resolution: DuplicateResolution | None = None
    duplicate_note: str | None = None

    def with_resolution(
        self,
        resolution: DuplicateResolution,
        duplicate_note: str | None = None,
    ) -> ManualLedgerIntakeRequest:
        if resolution == DuplicateResolution.ANNOTATE and not _non_empty_text(duplicate_note):
            raise LedgerValidationError("annotate resolution requires duplicate_note")
        note = duplicate_note if duplicate_note is None else duplicate_note.strip()
        return replace(self, duplicate_resolution=resolution, duplicate_note=note)

    def to_draft(self) -> LedgerEntryDraft:
        if not _non_empty_text(self.original_source_summary):
            raise LedgerValidationError("original_source_summary is required")
        duplicate_signature = build_duplicate_signature(self.ledger_type, self.payload)
        draft = LedgerEntryDraft(
            ledger_type=self.ledger_type,
            occurred_at=self.occurred_at,
            source_type="manual",
            source_id=self.source_id,
            created_by=self.created_by,
            payload=dict(self.payload),
            source_metadata={"original_source_summary": self.original_source_summary.strip()},
            duplicate_signature=duplicate_signature,
        )
        return validate_ledger_entry(draft)


@dataclass(frozen=True)
class AdapterLedgerIntakeRequest:
    ledger_type: str
    occurred_at: datetime
    source_id: str
    created_by: str
    payload: dict[str, Any]
    adapter_id: str
    original_source_summary: str
    source_event_id: str | None = None
    source_batch_id: str | None = None

    def to_draft(self) -> LedgerEntryDraft:
        if not _non_empty_text(self.adapter_id):
            raise LedgerValidationError("adapter_id is required")
        if not _non_empty_text(self.original_source_summary):
            raise LedgerValidationError("original_source_summary is required")
        if not (_non_empty_text(self.source_event_id) or _non_empty_text(self.source_batch_id)):
            raise LedgerValidationError("adapter intake requires source_event_id or source_batch_id")

        duplicate_signature = build_duplicate_signature(self.ledger_type, self.payload)
        source_event_id = _normalize_optional_text(self.source_event_id)
        source_batch_id = _normalize_optional_text(self.source_batch_id)
        idempotency_key = build_adapter_idempotency_key(
            adapter_id=self.adapter_id,
            ledger_type=self.ledger_type,
            source_event_id=source_event_id,
            source_batch_id=source_batch_id,
            duplicate_signature=duplicate_signature,
        )
        draft = LedgerEntryDraft(
            ledger_type=self.ledger_type,
            occurred_at=self.occurred_at,
            source_type="adapter",
            source_id=self.source_id,
            created_by=self.created_by,
            payload=dict(self.payload),
            source_metadata={
                "adapter_id": self.adapter_id.strip(),
                "original_source_summary": self.original_source_summary.strip(),
                **({"source_event_id": source_event_id} if source_event_id else {}),
                **({"source_batch_id": source_batch_id} if source_batch_id else {}),
            },
            duplicate_signature=duplicate_signature,
            idempotency_key=idempotency_key,
        )
        return validate_ledger_entry(draft)


class LedgerIntakeService:
    def __init__(self, repository: LedgerIntakeRepository) -> None:
        self.repository = repository

    def record_manual(self, request: ManualLedgerIntakeRequest) -> LedgerEntry:
        draft = request.to_draft()
        duplicates = self.repository.list_manual_duplicates(
            draft.ledger_type,
            draft.duplicate_signature or "",
        )
        if not duplicates:
            return self.repository.create_entry(draft)

        existing = duplicates[0]
        resolution = request.duplicate_resolution
        if resolution is None:
            raise DuplicateConflictError(existing.entry_no)
        if resolution == DuplicateResolution.MERGE:
            merged_payload = dict(existing.payload)
            merged_payload.update(draft.payload)
            return self.repository.update_payload(existing.entry_no, merged_payload)

        status = "duplicate-retained"
        if resolution == DuplicateResolution.ANNOTATE:
            if not _non_empty_text(request.duplicate_note):
                raise LedgerValidationError("annotate resolution requires duplicate_note")
            status = "manual-note"

        return self.repository.create_entry(
            replace(
                draft,
                duplicate_status=status,
                include_in_aggregation=False,
                duplicate_group_id=existing.entry_no,
                duplicate_note=request.duplicate_note,
            )
        )

    def import_adapter(self, request: AdapterLedgerIntakeRequest) -> LedgerEntry:
        draft = request.to_draft()
        existing = self.repository.find_by_idempotency_key(draft.idempotency_key or "")
        if existing is not None:
            return existing
        return self.repository.create_entry(draft)


def build_duplicate_signature(ledger_type: str, payload: dict[str, Any]) -> str:
    required_keys = DUPLICATE_KEY_FIELDS.get(ledger_type)
    if required_keys is None:
        raise LedgerValidationError(f"unsupported ledger_type for dedupe: {ledger_type}")
    signature_payload = {key: _required_payload_value(payload, key) for key in required_keys}
    if ledger_type == "operating":
        fact_fields = sorted(field for field in OPERATING_FACT_FIELDS if field in payload)
        if not fact_fields:
            raise LedgerValidationError("operating payload requires at least one fact field for dedupe")
        for field in fact_fields:
            signature_payload[field] = payload[field]
    return json.dumps(signature_payload, sort_keys=True, ensure_ascii=True)


def build_adapter_idempotency_key(
    *,
    adapter_id: str,
    ledger_type: str,
    source_event_id: str | None,
    source_batch_id: str | None,
    duplicate_signature: str,
) -> str:
    normalized_adapter_id = adapter_id.strip()
    if source_event_id:
        return f"event:{normalized_adapter_id}:{source_event_id}"
    if source_batch_id:
        return f"batch:{normalized_adapter_id}:{ledger_type.strip().lower()}:{source_batch_id}:{duplicate_signature}"
    raise LedgerValidationError("adapter intake requires source_event_id or source_batch_id")


DUPLICATE_KEY_FIELDS: dict[str, tuple[str, ...]] = {
    "market": ("date", "platform", "track", "competitor_sample", "observation_summary"),
    "execution": ("date", "ceu_id", "strategy_card_id", "platform", "content_form", "published_at"),
    "risk": ("date", "platform", "account", "risk_type", "severity"),
    "operating": ("date", "platform", "ceu_id"),
}
OPERATING_FACT_FIELDS = (
    "impressions",
    "reads",
    "plays",
    "interactions",
    "leads",
    "inquiries",
    "revenue",
    "cost",
    "labor_hours",
)


def _required_payload_value(payload: dict[str, Any], key: str) -> Any:
    value = payload.get(key)
    if value in (None, ""):
        raise LedgerValidationError(f"payload missing dedupe field: {key}")
    return value


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    if not _non_empty_text(value):
        raise LedgerValidationError("optional text fields must be non-empty when provided")
    return value.strip()


def _non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())