from __future__ import annotations

from typing import Protocol

from src.domain.ceu.models import CEULedgerSummary
from src.domain.ledger.models import LedgerEntry


class LedgerEntrySource(Protocol):
    def list_for_aggregation(self) -> list[LedgerEntry]:
        ...


class LedgerBackedCEUSummaryProvider:
    def __init__(self, ledger_repository: LedgerEntrySource) -> None:
        self.ledger_repository = ledger_repository

    def load(self, ceu_no: str) -> CEULedgerSummary:
        matching_entries = [
            entry
            for entry in self.ledger_repository.list_for_aggregation()
            if entry.source_id == ceu_no or entry.payload.get("ceu_id") == ceu_no
        ]
        operating_entries = [entry for entry in matching_entries if entry.ledger_type == "operating"]
        risk_entries = [entry for entry in matching_entries if entry.ledger_type == "risk"]

        performance_summary = {}
        if operating_entries:
            performance_summary = {
                "entry_count": len(operating_entries),
                "revenue_total": round(sum(_number(entry.payload.get("revenue")) for entry in operating_entries), 4),
                "net_profit_total": round(sum(_number(entry.payload.get("net_profit")) for entry in operating_entries), 4),
                "platforms": sorted({str(entry.payload.get("platform")) for entry in operating_entries if entry.payload.get("platform")}),
            }

        risk_summary = {}
        if risk_entries:
            risk_summary = {
                "entry_count": len(risk_entries),
                "latest_risk_level": risk_entries[-1].payload.get("severity") or risk_entries[-1].payload.get("risk_level"),
                "risk_types": sorted({str(entry.payload.get("risk_type")) for entry in risk_entries if entry.payload.get("risk_type")}),
            }

        labor_summary = {}
        labor_hours_total = round(sum(_number(entry.payload.get("labor_hours")) for entry in operating_entries), 4)
        if operating_entries and labor_hours_total > 0:
            labor_summary = {
                "entry_count": len([entry for entry in operating_entries if _number(entry.payload.get("labor_hours")) > 0]),
                "labor_hours_total": labor_hours_total,
            }

        return CEULedgerSummary(
            performance_summary=performance_summary,
            risk_summary=risk_summary,
            labor_summary=labor_summary,
        )


def _number(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return 0.0