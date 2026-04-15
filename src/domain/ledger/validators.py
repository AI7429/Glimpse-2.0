from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, Set

from src.domain.ledger.models import LedgerEntryDraft


class LedgerValidationError(ValueError):
    pass


ALLOWED_LEDGER_TYPES: Set[str] = {"market", "execution", "risk", "operating"}
ALLOWED_SOURCE_TYPES: Set[str] = {"manual", "adapter"}
ALLOWED_DUPLICATE_STATUSES: Set[str] = {"normal", "duplicate-retained", "manual-note"}
MINIMUM_PAYLOAD_FIELDS: Dict[str, Set[str]] = {
    "market": {"price_point", "instrument"},
    "execution": {"action", "target", "result"},
    "risk": {"risk_event", "severity"},
    "operating": {"event", "amount", "resource"},
}
PAYLOAD_TYPE_VALIDATORS: Dict[str, Dict[str, Callable[[Any], bool]]] = {
    "market": {
        "price_point": lambda value: _is_number(value),
        "instrument": lambda value: _non_empty_text(value),
    },
    "execution": {
        "action": lambda value: _non_empty_text(value),
        "target": lambda value: _non_empty_text(value),
        "result": lambda value: _non_empty_text(value),
    },
    "risk": {
        "risk_event": lambda value: _non_empty_text(value),
        "severity": lambda value: _non_empty_text(value),
    },
    "operating": {
        "event": lambda value: _non_empty_text(value),
        "amount": lambda value: _is_number(value),
        "resource": lambda value: _non_empty_text(value),
    },
}


def validate_ledger_entry(draft: LedgerEntryDraft) -> LedgerEntryDraft:
    ledger_type = _normalized_member(draft.ledger_type, "ledger_type", ALLOWED_LEDGER_TYPES)
    source_type = _normalized_member(draft.source_type, "source_type", ALLOWED_SOURCE_TYPES)

    if not isinstance(draft.occurred_at, datetime):
        raise LedgerValidationError("occurred_at must be a datetime")
    if draft.occurred_at.tzinfo is None:
        raise LedgerValidationError("occurred_at must be timezone-aware")
    if not _non_empty_text(draft.source_id):
        raise LedgerValidationError("source_id is required")
    if not _non_empty_text(draft.created_by):
        raise LedgerValidationError("created_by is required")
    if not isinstance(draft.payload, dict):
        raise LedgerValidationError("payload must be a dict")
    if not isinstance(draft.source_metadata, dict):
        raise LedgerValidationError("source_metadata must be a dict")

    duplicate_status = _normalized_member(
        draft.duplicate_status,
        "duplicate_status",
        ALLOWED_DUPLICATE_STATUSES,
    )
    if not isinstance(draft.include_in_aggregation, bool):
        raise LedgerValidationError("include_in_aggregation must be a bool")
    if draft.duplicate_note is not None and not _non_empty_text(draft.duplicate_note):
        raise LedgerValidationError("duplicate_note must be non-empty when provided")
    if draft.idempotency_key is not None and not _non_empty_text(draft.idempotency_key):
        raise LedgerValidationError("idempotency_key must be non-empty when provided")
    if draft.duplicate_signature is not None and not _non_empty_text(draft.duplicate_signature):
        raise LedgerValidationError("duplicate_signature must be non-empty when provided")

    missing_fields = _missing_required_fields(draft.payload, MINIMUM_PAYLOAD_FIELDS[ledger_type])
    if missing_fields:
        raise LedgerValidationError(
            f"payload missing required fields for {ledger_type}: {', '.join(missing_fields)}"
        )

    invalid_fields = _invalid_typed_fields(draft.payload, PAYLOAD_TYPE_VALIDATORS[ledger_type])
    if invalid_fields:
        raise LedgerValidationError(
            f"payload has invalid field types for {ledger_type}: {', '.join(invalid_fields)}"
        )

    return replace(
        draft,
        ledger_type=ledger_type,
        source_type=source_type,
        duplicate_status=duplicate_status,
        source_id=draft.source_id.strip(),
        created_by=draft.created_by.strip(),
        duplicate_group_id=_normalized_optional_text(draft.duplicate_group_id),
        duplicate_note=_normalized_optional_text(draft.duplicate_note),
        duplicate_signature=_normalized_optional_text(draft.duplicate_signature),
        idempotency_key=_normalized_optional_text(draft.idempotency_key),
        occurred_at=draft.occurred_at.astimezone(timezone.utc),
        source_metadata=_normalized_metadata(draft.source_metadata),
    )


def _normalized_member(value: str, field_name: str, allowed: Iterable[str]) -> str:
    if not _non_empty_text(value):
        raise LedgerValidationError(f"{field_name} is required")
    normalized = value.strip().lower()
    if normalized not in allowed:
        raise LedgerValidationError(f"{field_name} must be one of: {', '.join(sorted(allowed))}")
    return normalized


def _missing_required_fields(payload: Dict[str, object], required_fields: Set[str]) -> list[str]:
    missing = []
    for field in sorted(required_fields):
        if field not in payload or payload[field] in (None, ""):
            missing.append(field)
    return missing


def _invalid_typed_fields(
    payload: Dict[str, object],
    validators: Dict[str, Callable[[Any], bool]],
) -> list[str]:
    invalid = []
    for field, validator in validators.items():
        if field in payload and not validator(payload[field]):
            invalid.append(field)
    return invalid


def _non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _normalized_optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not _non_empty_text(value):
        raise LedgerValidationError("optional text fields must be non-empty when provided")
    return str(value).strip()


def _normalized_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    normalized: Dict[str, Any] = {}
    for key, value in metadata.items():
        if not _non_empty_text(key):
            raise LedgerValidationError("source_metadata keys must be non-empty strings")
        if isinstance(value, str):
            if not value.strip():
                raise LedgerValidationError(f"source_metadata[{key}] must be non-empty when string")
            normalized[key.strip()] = value.strip()
        else:
            normalized[key.strip()] = value
    return normalized