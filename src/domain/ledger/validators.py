from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, Set

from src.domain.ledger.models import LedgerEntryDraft


class LedgerValidationError(ValueError):
    pass


ALLOWED_LEDGER_TYPES: Set[str] = {"market", "execution", "risk", "operating"}
ALLOWED_SOURCE_TYPES: Set[str] = {"manual", "adapter"}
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
        source_id=draft.source_id.strip(),
        created_by=draft.created_by.strip(),
        occurred_at=draft.occurred_at.astimezone(timezone.utc),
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