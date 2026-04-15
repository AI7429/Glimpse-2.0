from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from src.domain.ledger.models import LedgerEntry
from src.domain.ledger.validators import LedgerValidationError


@dataclass(frozen=True)
class NetProfitCalculationInput:
    window_start: datetime
    window_end: datetime
    object_ref: dict[str, str] = field(default_factory=dict)
    source_id: str | None = None
    required_cost_fields: tuple[str, ...] = ("cash_cost", "labor_cost")


@dataclass(frozen=True)
class NetProfitEvidence:
    entry_no: str
    category: str
    field_name: str
    amount: float
    source_type: str
    source_id: str
    source_summary: str | None
    occurred_at: datetime
    object_ref: dict[str, str]


@dataclass(frozen=True)
class NetProfitCalculationResult:
    gross_revenue: float
    cash_cost: float
    labor_cost: float
    experiment_loss: float
    net_profit: float
    is_complete: bool
    missing_fields: list[str]
    incomplete_reasons: list[str]
    comparison_ready: bool
    window_start: datetime
    window_end: datetime
    object_ref: dict[str, str]
    evidence: list[NetProfitEvidence]


class NetProfitRepository(Protocol):
    def list_operating_entries_for_window(
        self,
        window_start: datetime,
        window_end: datetime,
        source_id: str | None = None,
    ) -> list[LedgerEntry]:
        ...


class NetProfitCalculationService:
    def __init__(self, repository: NetProfitRepository) -> None:
        self.repository = repository

    def calculate(self, query: NetProfitCalculationInput) -> NetProfitCalculationResult:
        _validate_window(query.window_start, query.window_end)

        entries = self.repository.list_operating_entries_for_window(
            query.window_start,
            query.window_end,
            source_id=query.source_id,
        )
        filtered_entries = [entry for entry in entries if _matches_object_ref(entry, query.object_ref)]

        totals = {
            "revenue": 0.0,
            "cash_cost": 0.0,
            "labor_cost": 0.0,
            "experiment_loss": 0.0,
        }
        evidence: list[NetProfitEvidence] = []
        seen_categories: set[str] = set()
        incomplete_reasons: list[str] = []

        for entry in filtered_entries:
            payload = entry.payload
            if _is_delayed(entry, query.window_end):
                incomplete_reasons.append(f"delayed:{entry.entry_no}")
            if _is_unconfirmed(entry):
                incomplete_reasons.append(f"unconfirmed:{entry.entry_no}")

            for category, field_name, amount in _extract_contributions(payload):
                totals[category] += amount
                seen_categories.add(category)
                evidence.append(
                    NetProfitEvidence(
                        entry_no=entry.entry_no,
                        category=category,
                        field_name=field_name,
                        amount=amount,
                        source_type=entry.source_type,
                        source_id=entry.source_id,
                        source_summary=_source_summary(entry),
                        occurred_at=entry.occurred_at,
                        object_ref=_object_ref_for_entry(entry),
                    )
                )

        missing_fields = [field_name for field_name in query.required_cost_fields if field_name not in seen_categories]
        normalized_reasons = sorted(set(incomplete_reasons))
        is_complete = not missing_fields and not normalized_reasons

        return NetProfitCalculationResult(
            gross_revenue=totals["revenue"],
            cash_cost=totals["cash_cost"],
            labor_cost=totals["labor_cost"],
            experiment_loss=totals["experiment_loss"],
            net_profit=totals["revenue"] - totals["cash_cost"] - totals["labor_cost"] - totals["experiment_loss"],
            is_complete=is_complete,
            missing_fields=missing_fields,
            incomplete_reasons=normalized_reasons,
            comparison_ready=is_complete,
            window_start=query.window_start,
            window_end=query.window_end,
            object_ref=dict(query.object_ref),
            evidence=evidence,
        )


def _validate_window(window_start: datetime, window_end: datetime) -> None:
    if window_start.tzinfo is None or window_end.tzinfo is None:
        raise LedgerValidationError("window_start and window_end must be timezone-aware")
    if window_start > window_end:
        raise LedgerValidationError("window_start must be before or equal to window_end")


def _matches_object_ref(entry: LedgerEntry, object_ref: dict[str, str]) -> bool:
    for key, value in object_ref.items():
        if key == "source_id":
            if entry.source_id != value:
                return False
            continue
        if str(entry.payload.get(key)) != value:
            return False
    return True


def _object_ref_for_entry(entry: LedgerEntry) -> dict[str, str]:
    object_ref: dict[str, str] = {}
    for key in ("ceu_id", "strategy_card_id", "platform"):
        value = entry.payload.get(key)
        if isinstance(value, str) and value.strip():
            object_ref[key] = value.strip()
    object_ref["source_id"] = entry.source_id
    return object_ref


def _extract_contributions(payload: dict[str, Any]) -> list[tuple[str, str, float]]:
    contributions: list[tuple[str, str, float]] = []

    revenue = _resolve_amount(payload, ("revenue",), resource_names=("revenue",))
    if revenue is not None:
        contributions.append(("revenue", revenue[0], revenue[1]))

    cash_cost = _resolve_amount(payload, ("cash_cost", "cost"), resource_names=("cost", "cash_cost"))
    if cash_cost is not None:
        contributions.append(("cash_cost", cash_cost[0], cash_cost[1]))

    labor_cost = _resolve_amount(payload, ("labor_cost",), resource_names=("labor_cost",))
    if labor_cost is not None:
        contributions.append(("labor_cost", labor_cost[0], labor_cost[1]))

    experiment_loss = _resolve_amount(
        payload,
        ("experiment_loss",),
        resource_names=("experiment_loss",),
    )
    if experiment_loss is not None:
        contributions.append(("experiment_loss", experiment_loss[0], experiment_loss[1]))

    return contributions


def _resolve_amount(
    payload: dict[str, Any],
    preferred_fields: tuple[str, ...],
    *,
    resource_names: tuple[str, ...],
) -> tuple[str, float] | None:
    for field_name in preferred_fields:
        value = payload.get(field_name)
        if _is_number(value):
            return field_name, float(value)

    resource = payload.get("resource")
    amount = payload.get("amount")
    if isinstance(resource, str) and resource.strip().lower() in resource_names and _is_number(amount):
        return "amount", float(amount)

    return None


def _is_delayed(entry: LedgerEntry, window_end: datetime) -> bool:
    return bool(
        entry.payload.get("is_delayed") is True
        or entry.source_metadata.get("arrived_late") is True
        or entry.created_at > window_end
    )


def _is_unconfirmed(entry: LedgerEntry) -> bool:
    status = entry.payload.get("status")
    return bool(
        entry.payload.get("is_confirmed") is False
        or entry.source_metadata.get("confirmed") is False
        or (isinstance(status, str) and status.strip().lower() in {"pending", "unconfirmed"})
    )


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _source_summary(entry: LedgerEntry) -> str | None:
    summary = entry.source_metadata.get("original_source_summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    return None