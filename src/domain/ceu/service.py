from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from src.domain.ceu.models import (
    CEUAssociationCompleteness,
    CEUDetail,
    CEUDraft,
    CEUGovernanceSnapshot,
    CEULedgerSummary,
    CEURecord,
    CEURestoreResult,
    CEUStrategyAssociation,
    CEUStatus,
)
from src.domain.strategy.models import StrategyCardRecord, StrategyCardStatus


class CEURepository(Protocol):
    def create(self, draft: CEUDraft) -> CEURecord:
        ...

    def get_by_ceu_no(self, ceu_no: str) -> CEURecord:
        ...

    def update(self, ceu_no: str, **changes: Any) -> CEURecord:
        ...

    def list_by_statuses(self, statuses: tuple[CEUStatus, ...]) -> list[CEURecord]:
        ...

    def list_all(self) -> list[CEURecord]:
        ...


class CEUSummaryProvider(Protocol):
    def load(self, ceu_no: str) -> CEULedgerSummary:
        ...


class StrategyCardReader(Protocol):
    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        ...


class CEUStrategyAssociationRepository(Protocol):
    def list_by_ceu(self, ceu_no: str) -> list[CEUStrategyAssociation | dict[str, Any]]:
        ...

    def list_by_strategy_card(self, strategy_card_no: str) -> list[CEUStrategyAssociation | dict[str, Any]]:
        ...


class NullCEUSummaryProvider:
    def load(self, ceu_no: str) -> CEULedgerSummary:
        return CEULedgerSummary()


class NullStrategyCardReader:
    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        raise LookupError(f"strategy card not found: {card_no}")


class NullCEUStrategyAssociationRepository:
    def list_by_ceu(self, ceu_no: str) -> list[CEUStrategyAssociation | dict[str, Any]]:
        return []

    def list_by_strategy_card(self, strategy_card_no: str) -> list[CEUStrategyAssociation | dict[str, Any]]:
        return []


class CEUService:
    def __init__(
        self,
        repository: CEURepository,
        summary_provider: CEUSummaryProvider | None = None,
        strategy_reader: StrategyCardReader | None = None,
        association_repository: CEUStrategyAssociationRepository | None = None,
        *,
        governance_default_owner: str = "governance-queue",
        remediation_window: timedelta = timedelta(days=3),
    ) -> None:
        self.repository = repository
        self.summary_provider = summary_provider or NullCEUSummaryProvider()
        self.strategy_reader = strategy_reader or NullStrategyCardReader()
        self.association_repository = association_repository or NullCEUStrategyAssociationRepository()
        self.governance_default_owner = governance_default_owner
        self.remediation_window = remediation_window

    def create(
        self,
        *,
        hypothesis: str,
        parent_asset_ref: str,
        target_frontstage: str,
        platform_variants: list[dict[str, Any]],
        relationship_summary: dict[str, Any],
        owner: str | None,
        created_by: str,
    ) -> CEURecord:
        normalized_variants = _normalize_platform_variants(platform_variants)
        draft = CEUDraft(
            hypothesis=_required_text(hypothesis, "hypothesis"),
            parent_asset_ref=_required_text(parent_asset_ref, "parent_asset_ref"),
            target_frontstage=_required_text(target_frontstage, "target_frontstage"),
            platform_variants=normalized_variants,
            relationship_summary=_normalize_relationship_summary(relationship_summary),
            owner=_optional_text(owner),
            created_by=_required_text(created_by, "created_by"),
            last_status_changed_by=_required_text(created_by, "created_by"),
        )
        return self.repository.create(draft)

    def update(
        self,
        ceu_no: str,
        *,
        hypothesis: str | None = None,
        parent_asset_ref: str | None = None,
        target_frontstage: str | None = None,
        platform_variants: list[dict[str, Any]] | None = None,
        relationship_summary: dict[str, Any] | None = None,
        owner: str | None = None,
        updated_by: str,
        reason: str,
    ) -> CEURecord:
        current = self.repository.get_by_ceu_no(ceu_no)
        now = _utc_now()
        changes: dict[str, Any] = {
            "updated_at": now,
        }
        _required_text(updated_by, "updated_by")
        _required_text(reason, "reason")
        if hypothesis is not None:
            changes["hypothesis"] = _required_text(hypothesis, "hypothesis")
        if parent_asset_ref is not None:
            changes["parent_asset_ref"] = _required_text(parent_asset_ref, "parent_asset_ref")
        if target_frontstage is not None:
            changes["target_frontstage"] = _required_text(target_frontstage, "target_frontstage")
        if platform_variants is not None:
            changes["platform_variants"] = _normalize_platform_variants(platform_variants)
        if relationship_summary is not None:
            changes["relationship_summary"] = _normalize_relationship_summary(relationship_summary)
        if owner is not None:
            changes["owner"] = _required_text(owner, "owner")
        if current.status in {CEUStatus.NEEDS_COMPLETION, CEUStatus.NEEDS_GOVERNANCE}:
            changes["governance"] = replace(
                current.governance,
                responsible_party=_required_text(owner or current.owner or self.governance_default_owner, "responsible_party"),
            )
        return self.repository.update(ceu_no, **changes)

    def archive(self, ceu_no: str, *, changed_by: str, reason: str) -> CEURecord:
        current = self.repository.get_by_ceu_no(ceu_no)
        if current.status == CEUStatus.ARCHIVED:
            return current
        now = _utc_now()
        return self.repository.update(
            ceu_no,
            status=CEUStatus.ARCHIVED,
            updated_at=now,
            last_status_change_at=now,
            last_status_change_reason=_required_text(reason, "reason"),
            last_status_changed_by=_required_text(changed_by, "changed_by"),
        )

    def list_default_candidates(self) -> list[CEURecord]:
        candidates: list[CEURecord] = []
        for ceu in self.repository.list_by_statuses((CEUStatus.ACTIVE,)):
            normalized = self._enforce_association_governance_if_needed(ceu, as_of=_utc_now(), changed_by=self.governance_default_owner)
            if normalized.status == CEUStatus.ACTIVE:
                candidates.append(normalized)
        return candidates

    def list_all(self) -> tuple[CEURecord, ...]:
        return tuple(self.repository.list_all())

    def get_detail(self, ceu_no: str) -> CEUDetail:
        ceu = self.repository.get_by_ceu_no(ceu_no)
        summaries = self.summary_provider.load(ceu_no)
        completeness = self._build_association_completeness(ceu)
        return CEUDetail(
            ceu=ceu,
            performance_summary=summaries.performance_summary,
            risk_summary=summaries.risk_summary,
            labor_summary=summaries.labor_summary,
            association_completeness=completeness,
        )

    def request_restore(self, ceu_no: str, *, requested_by: str, reason: str) -> CEURestoreResult:
        current = self.repository.get_by_ceu_no(ceu_no)
        if current.status not in {CEUStatus.ARCHIVED, CEUStatus.NEEDS_COMPLETION, CEUStatus.NEEDS_GOVERNANCE}:
            raise ValueError("ceu can only be restored from archived or governance-blocked states")

        detail = self.get_detail(ceu_no)
        missing_items = self._collect_restore_missing_items(detail)
        if not missing_items:
            now = _utc_now()
            restored = self.repository.update(
                ceu_no,
                status=CEUStatus.ACTIVE,
                governance=CEUGovernanceSnapshot(),
                updated_at=now,
                last_status_change_at=now,
                last_status_change_reason=_required_text(reason, "reason"),
                last_status_changed_by=_required_text(requested_by, "requested_by"),
            )
            return CEURestoreResult(
                ceu=restored,
                restored=True,
                missing_items=(),
                responsible_party=None,
                review_due_at=None,
                governance_status=None,
                retry_blocked=False,
            )

        responsible_party = current.owner or current.governance.responsible_party or self.governance_default_owner
        now = _utc_now()
        is_escalated = current.status == CEUStatus.NEEDS_GOVERNANCE
        governance = CEUGovernanceSnapshot(
            responsible_party=responsible_party,
            missing_items=missing_items,
            review_due_at=now + self.remediation_window,
            governance_status=current.governance.governance_status if is_escalated else "remediation-required",
            governance_priority=current.governance.governance_priority if is_escalated else "normal",
            retry_blocked=True,
            escalated_at=current.governance.escalated_at if is_escalated else None,
            escalation_reason=current.governance.escalation_reason if is_escalated else None,
        )
        blocked = self.repository.update(
            ceu_no,
            status=CEUStatus.NEEDS_GOVERNANCE if is_escalated else CEUStatus.NEEDS_COMPLETION,
            governance=governance,
            updated_at=now,
            last_status_change_at=now,
            last_status_change_reason=_required_text(reason, "reason"),
            last_status_changed_by=_required_text(requested_by, "requested_by"),
        )
        return CEURestoreResult(
            ceu=blocked,
            restored=False,
            missing_items=missing_items,
            responsible_party=responsible_party,
            review_due_at=governance.review_due_at,
            governance_status=governance.governance_status,
            retry_blocked=True,
        )

    def run_governance_check(self, *, as_of: datetime | None = None) -> list[CEURecord]:
        timestamp = as_of or _utc_now()
        updated: list[CEURecord] = []
        for ceu in self.repository.list_by_statuses((CEUStatus.ACTIVE,)):
            normalized = self._enforce_association_governance_if_needed(
                ceu,
                as_of=timestamp,
                changed_by=self.governance_default_owner,
            )
            if normalized.status != ceu.status:
                updated.append(normalized)
        for ceu in self.repository.list_by_statuses((CEUStatus.NEEDS_COMPLETION, CEUStatus.NEEDS_GOVERNANCE)):
            review_due_at = ceu.governance.review_due_at
            if review_due_at is None or review_due_at >= timestamp:
                continue
            if (
                ceu.status == CEUStatus.NEEDS_GOVERNANCE
                and ceu.governance.governance_priority == "high"
                and ceu.governance.escalated_at is not None
            ):
                continue
            governance = replace(
                ceu.governance,
                responsible_party=ceu.governance.responsible_party or ceu.owner or self.governance_default_owner,
                governance_status="escalated",
                governance_priority="high",
                retry_blocked=True,
                escalated_at=ceu.governance.escalated_at or timestamp,
                escalation_reason=ceu.governance.escalation_reason or "review deadline exceeded",
            )
            updated.append(
                self.repository.update(
                    ceu.ceu_no,
                    status=CEUStatus.NEEDS_GOVERNANCE,
                    governance=governance,
                    updated_at=timestamp,
                    last_status_change_at=timestamp,
                    last_status_change_reason="governance escalation",
                    last_status_changed_by=self.governance_default_owner,
                )
            )
        return updated

    def list_governance_queue(self) -> list[CEURecord]:
        self.run_governance_check()
        return sorted(
            self.repository.list_by_statuses((CEUStatus.NEEDS_COMPLETION, CEUStatus.NEEDS_GOVERNANCE)),
            key=lambda ceu: (
                0 if ceu.status == CEUStatus.NEEDS_GOVERNANCE else 1,
                ceu.governance.review_due_at or datetime.max.replace(tzinfo=timezone.utc),
                ceu.ceu_no,
            ),
        )

    def _collect_restore_missing_items(self, detail: CEUDetail) -> tuple[str, ...]:
        missing: list[str] = []
        if not detail.association_completeness.has_valid_association:
            missing.extend(item for item in detail.association_completeness.missing_items if item not in missing)
        if not _platform_variants_complete(detail.ceu.platform_variants):
            missing.append("platform-variant-incomplete")
        if not detail.risk_summary:
            missing.append("risk-summary-missing")
        if detail.ceu.status not in {CEUStatus.ARCHIVED, CEUStatus.NEEDS_COMPLETION, CEUStatus.NEEDS_GOVERNANCE}:
            missing.append("status-not-restorable")
        return tuple(missing)

    def _build_association_completeness(self, ceu: CEURecord) -> CEUAssociationCompleteness:
        associations = self.association_repository.list_by_ceu(ceu.ceu_no)
        if not associations:
            return CEUAssociationCompleteness(
                has_valid_association=False,
                blocking_reason="strategy-card-association-missing",
                missing_items=("strategy-card-association-missing",),
            )

        has_valid = False
        for association in associations:
            card_no = _association_value(association, "strategy_card_no")
            if not _is_non_empty_text(card_no):
                continue
            try:
                card = self.strategy_reader.get_by_card_no(card_no)
            except LookupError:
                continue
            if card.status != StrategyCardStatus.RETIRED:
                has_valid = True
                break

        if has_valid:
            return CEUAssociationCompleteness(has_valid_association=True)

        return CEUAssociationCompleteness(
            has_valid_association=False,
            blocking_reason="strategy-card-association-missing",
            missing_items=("strategy-card-association-missing",),
        )

    def _enforce_association_governance_if_needed(
        self,
        ceu: CEURecord,
        *,
        as_of: datetime,
        changed_by: str,
    ) -> CEURecord:
        if ceu.status != CEUStatus.ACTIVE:
            return ceu
        completeness = self._build_association_completeness(ceu)
        if completeness.has_valid_association:
            return ceu
        governance = CEUGovernanceSnapshot(
            responsible_party=ceu.owner or ceu.governance.responsible_party or self.governance_default_owner,
            missing_items=completeness.missing_items,
            review_due_at=ceu.governance.review_due_at or as_of + self.remediation_window,
            governance_status=ceu.governance.governance_status or "remediation-required",
            governance_priority=ceu.governance.governance_priority or "normal",
            retry_blocked=True,
            escalated_at=ceu.governance.escalated_at,
            escalation_reason=ceu.governance.escalation_reason,
        )
        return self.repository.update(
            ceu.ceu_no,
            status=CEUStatus.NEEDS_COMPLETION,
            governance=governance,
            updated_at=as_of,
            last_status_change_at=as_of,
            last_status_change_reason=completeness.blocking_reason or "association remediation required",
            last_status_changed_by=_required_text(changed_by, "changed_by"),
        )


def _normalize_platform_variants(platform_variants: list[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
    if not platform_variants:
        raise ValueError("platform_variants must not be empty")
    normalized: list[dict[str, Any]] = []
    for variant in platform_variants:
        if not isinstance(variant, dict):
            raise ValueError("platform_variants must contain objects")
        platform = _required_text(str(variant.get("platform", "")), "platform")
        variant_ref = variant.get("variant_ref") or variant.get("variant_id")
        normalized.append(
            {
                "platform": platform,
                "variant_ref": _required_text(str(variant_ref or ""), "variant_ref"),
                **{key: value for key, value in variant.items() if key not in {"platform", "variant_id", "variant_ref"}},
            }
        )
    return tuple(normalized)


def _normalize_relationship_summary(summary: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(summary, dict):
        raise ValueError("relationship_summary must be an object")
    strategy_refs = [item.strip() for item in summary.get("strategy_card_refs", []) if _is_non_empty_text(item)]
    normalized = dict(summary)
    normalized["strategy_card_refs"] = strategy_refs
    normalized["strategy_card_count"] = len(strategy_refs)
    return normalized


def _association_value(association: CEUStrategyAssociation | dict[str, Any], key: str) -> Any:
    if isinstance(association, dict):
        return association.get(key)
    return getattr(association, key)


def _platform_variants_complete(platform_variants: tuple[dict[str, Any], ...]) -> bool:
    return bool(platform_variants) and all(
        _is_non_empty_text(variant.get("platform")) and _is_non_empty_text(variant.get("variant_ref"))
        for variant in platform_variants
    )


def _required_text(value: str, field_name: str) -> str:
    if not _is_non_empty_text(value):
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    return _required_text(value, "optional_text")


def _is_non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)