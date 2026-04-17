from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Protocol

from src.domain.approval.models import (
    ApprovalAction,
    ApprovalContextEvent,
    ApprovalDecision,
    ApprovalDecisionDraft,
    ApprovalDecisionType,
    ApprovalGateResult,
    ApprovalRequest,
    ApprovalRequestDetail,
    ApprovalRequestDraft,
    ApprovalStatus,
    RiskLevel,
)


class ApprovalRequestRepository(Protocol):
    def create(self, draft: ApprovalRequestDraft) -> ApprovalRequest:
        ...

    def get_by_approval_no(self, approval_no: str) -> ApprovalRequest:
        ...

    def update_status(self, approval_no: str, *, status: ApprovalStatus) -> ApprovalRequest:
        ...

    def update_status_with_decision(
        self,
        approval_no: str,
        *,
        status: ApprovalStatus,
        decision_draft: ApprovalDecisionDraft,
    ) -> ApprovalRequest:
        ...

    def create_resubmitted_request(
        self,
        *,
        decision_draft: ApprovalDecisionDraft,
        request_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        ...

    def invalidate_and_create_reapproval(
        self,
        approval_no: str,
        *,
        invalid_status: ApprovalStatus,
        invalidation_decision_draft: ApprovalDecisionDraft,
        reapproval_draft: ApprovalRequestDraft,
    ) -> ApprovalRequest:
        ...

    def record_decision(self, draft: ApprovalDecisionDraft) -> ApprovalDecision:
        ...

    def list_decisions(self, approval_no: str) -> list[ApprovalDecision]:
        ...

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        ...

    def list_by_subject(self, subject_type: str, subject_id: str) -> list[ApprovalRequest]:
        ...

    def list_by_statuses(self, statuses: tuple[ApprovalStatus, ...]) -> list[ApprovalRequest]:
        ...


class RiskClassificationService:
    LOW_RISK_ACTIONS = {
        "reuse-validated-template",
        "invoke-validated-skill",
    }
    MEDIUM_RISK_ACTIONS = {
        "trial-new-platform",
        "trial-new-frontstage",
        "increase-budget",
        "promote-strategy-card",
    }
    HIGH_RISK_ACTIONS = {
        "bulk-account-expansion",
        "scale-large-volume",
        "resume-after-major-risk-event",
        "reallocate-cross-frontstage-resources",
    }

    def classify(self, action_type: str) -> tuple[RiskLevel, bool]:
        normalized = _required_text(action_type, "action_type")
        if normalized in self.LOW_RISK_ACTIONS:
            return RiskLevel.LOW, False
        if normalized in self.MEDIUM_RISK_ACTIONS:
            return RiskLevel.MEDIUM, False
        if normalized in self.HIGH_RISK_ACTIONS:
            return RiskLevel.HIGH, False
        return RiskLevel.HIGH, True


@dataclass(frozen=True)
class _ApprovalValidityAssessment:
    invalid_status: ApprovalStatus | None = None
    decision_type: ApprovalDecisionType | None = None
    reason_code: str | None = None
    comment: str | None = None
    metadata: dict[str, object] | None = None
    reapproval_payload: dict[str, object] | None = None
    blocking_reason: str | None = None


class ApprovalService:
    MEDIUM_RISK_APPROVAL_WINDOW = timedelta(hours=24)
    HIGH_RISK_APPROVAL_WINDOW = timedelta(hours=4)

    def __init__(
        self,
        repository: ApprovalRequestRepository,
        classifier: RiskClassificationService | None = None,
    ) -> None:
        self.repository = repository
        self.classifier = classifier or RiskClassificationService()

    def evaluate_action(
        self,
        action: ApprovalAction,
        *,
        request_type: str = "execution-gate",
        context_events: tuple[ApprovalContextEvent, ...] = (),
    ) -> ApprovalGateResult:
        normalized_action = self._normalize_action(action, context_events=context_events)
        risk_level, fallback_used = self.classifier.classify(normalized_action.action_type)
        if risk_level == RiskLevel.LOW:
            audit_record = self.repository.create(
                ApprovalRequestDraft(
                    request_type=_required_text(request_type, "request_type"),
                    risk_level=risk_level,
                    subject_type=normalized_action.subject_type,
                    subject_id=normalized_action.subject_id,
                    action_type=normalized_action.action_type,
                    action_payload=normalized_action.action_payload,
                    action_requested_by=normalized_action.requested_by,
                    action_requested_at=normalized_action.requested_at,
                    required_approvals=0,
                    status=ApprovalStatus.APPROVED,
                    created_by=normalized_action.requested_by,
                )
            )
            return ApprovalGateResult(
                allowed=True,
                risk_level=risk_level,
                approval_required=False,
                approval_request=None,
                blocking_reason=None,
                audit_ref=audit_record.approval_no,
                fallback_used=fallback_used,
            )

        lookup_payloads = self._request_lookup_payloads(
            normalized_action.action_payload,
            context_events,
        )
        existing = self._latest_request(
            request_type,
            normalized_action.subject_type,
            normalized_action.subject_id,
            normalized_action.action_type,
            lookup_payloads,
        )
        if existing is not None and existing.status == ApprovalStatus.APPROVED:
            assessment = self._assess_validity(
                existing,
                normalized_action,
                risk_level,
                context_events,
            )
            if assessment.invalid_status is not None:
                existing = self.repository.invalidate_and_create_reapproval(
                    existing.approval_no,
                    invalid_status=assessment.invalid_status,
                    invalidation_decision_draft=ApprovalDecisionDraft(
                        approval_no=existing.approval_no,
                        decision_type=assessment.decision_type,
                        actor="system",
                        occurred_at=_utc_now(),
                        comment=assessment.comment,
                        reason_code=assessment.reason_code,
                        source_request_no=existing.source_approval_no,
                        metadata=assessment.metadata or {},
                    ),
                    reapproval_draft=self._build_pending_request_draft(
                        normalized_action,
                        risk_level,
                        request_type,
                        source_approval_no=existing.approval_no,
                        action_payload=assessment.reapproval_payload,
                    ),
                )
                return ApprovalGateResult(
                    allowed=False,
                    risk_level=risk_level,
                    approval_required=True,
                    approval_request=existing,
                    blocking_reason=assessment.blocking_reason,
                    audit_ref=existing.approval_no,
                    fallback_used=fallback_used,
                )
            return ApprovalGateResult(
                allowed=True,
                risk_level=risk_level,
                approval_required=True,
                approval_request=existing,
                blocking_reason=None,
                audit_ref=existing.approval_no,
                fallback_used=fallback_used,
            )

        if existing is None or existing.status in {
            ApprovalStatus.REJECTED,
            ApprovalStatus.CANCELLED,
            ApprovalStatus.EXPIRED,
            ApprovalStatus.CONTEXT_INVALIDATED,
        }:
            existing = self._create_pending_request(
                normalized_action,
                risk_level,
                request_type,
                source_approval_no=existing.approval_no if existing is not None else None,
            )
            if existing.status == ApprovalStatus.APPROVED:
                return ApprovalGateResult(
                    allowed=True,
                    risk_level=risk_level,
                    approval_required=True,
                    approval_request=existing,
                    blocking_reason=None,
                    audit_ref=existing.approval_no,
                    fallback_used=fallback_used,
                )

        blocking_reason = self._blocking_reason(risk_level, fallback_used)
        return ApprovalGateResult(
            allowed=False,
            risk_level=risk_level,
            approval_required=True,
            approval_request=existing,
            blocking_reason=blocking_reason,
            audit_ref=existing.approval_no,
            fallback_used=fallback_used,
        )

    def list_pending_requests(self) -> list[ApprovalRequest]:
        return self.repository.list_by_statuses((ApprovalStatus.PENDING,))

    def approve(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...] = (),
        comment: str | None = None,
        reason_code: str = "manual-approval",
        occurred_at: datetime | None = None,
    ) -> ApprovalRequest:
        return self._record_terminal_decision(
            approval_no,
            actor=actor,
            capabilities=capabilities,
            decision_type=ApprovalDecisionType.APPROVED,
            status=ApprovalStatus.APPROVED,
            comment=comment,
            reason_code=reason_code,
            occurred_at=occurred_at,
        )

    def reject(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...] = (),
        comment: str | None = None,
        reason_code: str = "manual-rejection",
        occurred_at: datetime | None = None,
    ) -> ApprovalRequest:
        return self._record_terminal_decision(
            approval_no,
            actor=actor,
            capabilities=capabilities,
            decision_type=ApprovalDecisionType.REJECTED,
            status=ApprovalStatus.REJECTED,
            comment=comment,
            reason_code=reason_code,
            occurred_at=occurred_at,
        )

    def cancel(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...] = (),
        comment: str | None = None,
        reason_code: str = "manual-cancel",
        occurred_at: datetime | None = None,
    ) -> ApprovalRequest:
        return self._record_terminal_decision(
            approval_no,
            actor=actor,
            capabilities=capabilities,
            decision_type=ApprovalDecisionType.CANCELLED,
            status=ApprovalStatus.CANCELLED,
            comment=comment,
            reason_code=reason_code,
            occurred_at=occurred_at,
        )

    def resubmit(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...] = (),
        comment: str | None = None,
        reason_code: str = "manual-resubmit",
        occurred_at: datetime | None = None,
    ) -> ApprovalRequest:
        current = self.repository.get_by_approval_no(approval_no)
        if current.status not in {
            ApprovalStatus.REJECTED,
            ApprovalStatus.CANCELLED,
            ApprovalStatus.EXPIRED,
            ApprovalStatus.CONTEXT_INVALIDATED,
        }:
            raise ValueError("only rejected, cancelled or invalidated requests can be resubmitted")
        normalized_actor = _required_text(actor, "actor")
        self._ensure_resubmit_capability(
            current,
            actor=normalized_actor,
            capabilities=capabilities,
        )
        event_time = occurred_at or _utc_now()
        return self.repository.create_resubmitted_request(
            decision_draft=ApprovalDecisionDraft(
                approval_no=approval_no,
                decision_type=ApprovalDecisionType.RESUBMITTED,
                actor=normalized_actor,
                occurred_at=event_time,
                comment=comment,
                reason_code=reason_code,
                source_request_no=approval_no,
            ),
            request_draft=ApprovalRequestDraft(
                request_type=current.request_type,
                risk_level=current.risk_level,
                subject_type=current.subject_type,
                subject_id=current.subject_id,
                action_type=current.action_type,
                action_payload=current.action_payload,
                action_requested_by=normalized_actor,
                action_requested_at=event_time,
                required_approvals=current.required_approvals,
                status=ApprovalStatus.PENDING,
                created_by=normalized_actor,
                source_approval_no=current.approval_no,
            ),
        )

    def adjudicate_invalidation(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...] = (),
        final_source: str,
        comment: str,
        occurred_at: datetime | None = None,
    ) -> ApprovalDecision:
        current = self.repository.get_by_approval_no(approval_no)
        if current.status not in {ApprovalStatus.EXPIRED, ApprovalStatus.CONTEXT_INVALIDATED}:
            raise ValueError("governance adjudication only applies to invalidated approvals")
        normalized_actor = _required_text(actor, "actor")
        self._ensure_adjudication_capability(current, capabilities=capabilities)
        event_time = occurred_at or _utc_now()
        return self.repository.record_decision(
            ApprovalDecisionDraft(
                approval_no=approval_no,
                decision_type=ApprovalDecisionType.GOVERNANCE_ADJUDICATED,
                actor=normalized_actor,
                occurred_at=event_time,
                comment=_required_text(comment, "comment"),
                reason_code="governance-adjudication",
                source_request_no=current.source_approval_no,
                metadata={"final_source": _required_text(final_source, "final_source")},
            )
        )

    def get_request_detail(self, approval_no: str) -> ApprovalRequestDetail:
        return self.repository.get_request_detail(approval_no)

    def _latest_request(
        self,
        request_type: str,
        subject_type: str,
        subject_id: str,
        action_type: str,
        action_payloads: tuple[dict[str, object], ...],
    ) -> ApprovalRequest | None:
        matching = [
            request
            for request in self.repository.list_by_subject(subject_type, subject_id)
            if request.request_type == request_type
            and request.action_type == action_type
            and request.action_payload in action_payloads
        ]
        if not matching:
            return None
        return sorted(matching, key=lambda request: (request.created_at, request.approval_no))[-1]

    def _build_pending_request_draft(
        self,
        action: ApprovalAction,
        risk_level: RiskLevel,
        request_type: str,
        *,
        source_approval_no: str | None = None,
        action_payload: dict[str, object] | None = None,
    ) -> ApprovalRequestDraft:
        return ApprovalRequestDraft(
            request_type=_required_text(request_type, "request_type"),
            risk_level=risk_level,
            subject_type=action.subject_type,
            subject_id=action.subject_id,
            action_type=action.action_type,
            action_payload=action_payload or action.action_payload,
            action_requested_by=action.requested_by,
            action_requested_at=action.requested_at or _utc_now(),
            required_approvals=1,
            status=ApprovalStatus.PENDING,
            created_by=action.requested_by,
            source_approval_no=source_approval_no,
        )

    def _create_pending_request(
        self,
        action: ApprovalAction,
        risk_level: RiskLevel,
        request_type: str,
        *,
        source_approval_no: str | None = None,
        action_payload: dict[str, object] | None = None,
    ) -> ApprovalRequest:
        return self.repository.create(
            self._build_pending_request_draft(
                action,
                risk_level,
                request_type,
                source_approval_no=source_approval_no,
                action_payload=action_payload,
            )
        )

    def _record_terminal_decision(
        self,
        approval_no: str,
        *,
        actor: str,
        capabilities: tuple[str, ...],
        decision_type: ApprovalDecisionType,
        status: ApprovalStatus,
        comment: str | None,
        reason_code: str,
        occurred_at: datetime | None,
    ) -> ApprovalRequest:
        current = self.repository.get_by_approval_no(approval_no)
        normalized_actor = _required_text(actor, "actor")
        self._ensure_decision_capability(
            current,
            decision_type=decision_type,
            actor=normalized_actor,
            capabilities=capabilities,
        )
        if current.status != ApprovalStatus.PENDING:
            raise ValueError("terminal approval requests cannot be directly rewritten")
        event_time = occurred_at or _utc_now()
        return self.repository.update_status_with_decision(
            approval_no,
            status=status,
            decision_draft=ApprovalDecisionDraft(
                approval_no=approval_no,
                decision_type=decision_type,
                actor=normalized_actor,
                occurred_at=event_time,
                comment=comment,
                reason_code=reason_code,
                source_request_no=current.source_approval_no,
            ),
        )

    def _ensure_decision_capability(
        self,
        request: ApprovalRequest,
        *,
        decision_type: ApprovalDecisionType,
        actor: str,
        capabilities: tuple[str, ...],
    ) -> None:
        if request.request_type != "protected-action-governance":
            return

        normalized_capabilities = _normalize_capabilities(capabilities)
        if decision_type in {ApprovalDecisionType.APPROVED, ApprovalDecisionType.REJECTED}:
            if "governance_approve" in normalized_capabilities:
                return
            raise ValueError(
                "governance_approve capability is required for protected-action-governance decisions"
            )

        if decision_type == ApprovalDecisionType.CANCELLED:
            if "governance_approve" in normalized_capabilities:
                return
            if (
                "governance_initiate" in normalized_capabilities
                and actor in {request.created_by, request.action_requested_by}
            ):
                return
            raise ValueError(
                "protected-action-governance cancellation requires governance_approve or the original initiator with governance_initiate"
            )

    def _ensure_resubmit_capability(
        self,
        request: ApprovalRequest,
        *,
        actor: str,
        capabilities: tuple[str, ...],
    ) -> None:
        if request.request_type != "protected-action-governance":
            return

        normalized_capabilities = _normalize_capabilities(capabilities)
        if "governance_approve" in normalized_capabilities:
            return
        if (
            "governance_initiate" in normalized_capabilities
            and actor in {request.created_by, request.action_requested_by}
        ):
            return
        raise ValueError(
            "protected-action-governance resubmission requires governance_approve or the original initiator with governance_initiate"
        )

    def _ensure_adjudication_capability(
        self,
        request: ApprovalRequest,
        *,
        capabilities: tuple[str, ...],
    ) -> None:
        if request.request_type != "protected-action-governance":
            return

        normalized_capabilities = _normalize_capabilities(capabilities)
        if "governance_approve" in normalized_capabilities:
            return
        raise ValueError(
            "governance_approve capability is required for protected-action-governance adjudication"
        )

    def _request_lookup_payloads(
        self,
        action_payload: dict[str, object],
        context_events: tuple[ApprovalContextEvent, ...],
    ) -> tuple[dict[str, object], ...]:
        payloads: list[dict[str, object]] = [action_payload]
        remaining_scope = self._remaining_scope(context_events)
        if remaining_scope is not None:
            reapproval_payload = self._payload_for_reapproval(action_payload, remaining_scope)
            if reapproval_payload not in payloads:
                payloads.append(reapproval_payload)
        return tuple(payloads)

    def _assess_validity(
        self,
        request: ApprovalRequest,
        action: ApprovalAction,
        risk_level: RiskLevel,
        context_events: tuple[ApprovalContextEvent, ...],
    ) -> _ApprovalValidityAssessment:
        approved_at = self._approved_at(request)
        expiry_window = self._expiry_window_for(risk_level)
        remaining_scope = self._remaining_scope(context_events)
        if approved_at is not None and expiry_window is not None and action.requested_at > approved_at + expiry_window:
            metadata: dict[str, object] = {
                "sources": ["time-window"],
                "approved_at": approved_at.isoformat(),
                "expires_at": (approved_at + expiry_window).isoformat(),
            }
            if remaining_scope is not None:
                metadata["remaining_scope"] = remaining_scope
            return _ApprovalValidityAssessment(
                invalid_status=ApprovalStatus.EXPIRED,
                decision_type=ApprovalDecisionType.EXPIRED,
                reason_code=f"approval-expired-{risk_level.value}",
                comment="approval window expired before execution resumed",
                metadata=metadata,
                reapproval_payload=self._payload_for_reapproval(action.action_payload, remaining_scope),
                blocking_reason="approval-expired-reapproval-required",
            )

        invalidating_sources: list[str] = []
        preserving_sources: list[str] = []
        for event in context_events:
            effect = self._event_effect(request, event)
            if effect == "invalidate":
                invalidating_sources.append(event.event_type)
            elif effect == "preserve":
                preserving_sources.append(event.event_type)

        if invalidating_sources and preserving_sources:
            metadata = {
                "sources": invalidating_sources + preserving_sources,
                "conflict_sources": invalidating_sources + preserving_sources,
                "resolution_required": True,
            }
            if remaining_scope is not None:
                metadata["remaining_scope"] = remaining_scope
            return _ApprovalValidityAssessment(
                invalid_status=ApprovalStatus.CONTEXT_INVALIDATED,
                decision_type=ApprovalDecisionType.CONTEXT_INVALIDATED,
                reason_code="approval-context-invalidation-conflict",
                comment="conflicting approval validity signals require governance adjudication",
                metadata=metadata,
                reapproval_payload=self._payload_for_reapproval(action.action_payload, remaining_scope),
                blocking_reason="approval-context-invalidated-reapproval-required",
            )

        if invalidating_sources:
            metadata = {"sources": invalidating_sources, "resolution_required": False}
            if remaining_scope is not None:
                metadata["remaining_scope"] = remaining_scope
            return _ApprovalValidityAssessment(
                invalid_status=ApprovalStatus.CONTEXT_INVALIDATED,
                decision_type=ApprovalDecisionType.CONTEXT_INVALIDATED,
                reason_code="approval-context-invalidated",
                comment="approval context changed and requires reapproval",
                metadata=metadata,
                reapproval_payload=self._payload_for_reapproval(action.action_payload, remaining_scope),
                blocking_reason="approval-context-invalidated-reapproval-required",
            )

        return _ApprovalValidityAssessment()

    def _approved_at(self, request: ApprovalRequest) -> datetime | None:
        approved_decisions = [
            decision
            for decision in self.repository.list_decisions(request.approval_no)
            if decision.decision_type == ApprovalDecisionType.APPROVED
        ]
        if approved_decisions:
            return approved_decisions[-1].occurred_at
        return None

    def _expiry_window_for(self, risk_level: RiskLevel) -> timedelta | None:
        if risk_level == RiskLevel.MEDIUM:
            return self.MEDIUM_RISK_APPROVAL_WINDOW
        if risk_level == RiskLevel.HIGH:
            return self.HIGH_RISK_APPROVAL_WINDOW
        return None

    def _event_effect(self, request: ApprovalRequest, event: ApprovalContextEvent) -> str | None:
        explicit_effect = event.details.get("approval_effect")
        if explicit_effect in {"invalidate", "preserve"}:
            return explicit_effect

        if event.event_type == "risk-event":
            new_risk_level = event.details.get("new_risk_level")
            if isinstance(new_risk_level, str):
                parsed_risk_level = _parse_risk_level(new_risk_level)
                if parsed_risk_level is None:
                    return "invalidate"
                if parsed_risk_level != request.risk_level:
                    if _risk_rank(parsed_risk_level) > _risk_rank(request.risk_level):
                        return "invalidate"

        if event.event_type == "budget-change-event":
            approved_amount = request.action_payload.get("amount")
            proposed_amount = event.details.get("proposed_amount")
            if isinstance(approved_amount, (int, float)) and isinstance(proposed_amount, (int, float)):
                if proposed_amount > approved_amount:
                    return "invalidate"

        if event.event_type in {
            "platform-rule-event",
            "account-state-event",
            "resource-version-change-event",
            "execution-scope-change-event",
        }:
            if event.details.get("changed", True):
                return "invalidate"

        return None

    def _remaining_scope(self, context_events: tuple[ApprovalContextEvent, ...]) -> dict[str, object] | None:
        for event in context_events:
            remaining_scope = event.details.get("remaining_scope")
            if event.event_type == "partial-execution" and isinstance(remaining_scope, dict):
                return remaining_scope
        return None

    def _payload_for_reapproval(
        self,
        action_payload: dict[str, object],
        remaining_scope: dict[str, object] | None,
    ) -> dict[str, object]:
        if remaining_scope is None:
            return action_payload
        updated_payload = dict(action_payload)
        updated_payload["remaining_scope"] = remaining_scope
        return updated_payload

    def _normalize_action(
        self,
        action: ApprovalAction,
        *,
        context_events: tuple[ApprovalContextEvent, ...] = (),
    ) -> ApprovalAction:
        return replace(
            action,
            action_type=_required_text(action.action_type, "action_type"),
            subject_type=_required_text(action.subject_type, "subject_type"),
            subject_id=_required_text(action.subject_id, "subject_id"),
            requested_by=_required_text(action.requested_by, "requested_by"),
            requested_at=action.requested_at or self._requested_at_from_context(context_events),
        )

    def _requested_at_from_context(
        self,
        context_events: tuple[ApprovalContextEvent, ...],
    ) -> datetime:
        if context_events:
            return max(event.occurred_at for event in context_events)
        return _utc_now()

    def _blocking_reason(self, risk_level: RiskLevel, fallback_used: bool) -> str:
        if fallback_used:
            return "approval-required-unknown-action-default-high-risk"
        if risk_level == RiskLevel.MEDIUM:
            return "approval-required-medium-risk"
        return "approval-required-high-risk"


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _risk_rank(risk_level: RiskLevel) -> int:
    if risk_level == RiskLevel.LOW:
        return 1
    if risk_level == RiskLevel.MEDIUM:
        return 2
    return 3


def _normalize_capabilities(capabilities: tuple[str, ...]) -> set[str]:
    normalized: set[str] = set()
    for capability in capabilities:
        normalized.add(_required_text(capability, "capability"))
    return normalized


def _parse_risk_level(value: str) -> RiskLevel | None:
    normalized = value.strip().lower()
    try:
        return RiskLevel(normalized)
    except ValueError:
        return None
