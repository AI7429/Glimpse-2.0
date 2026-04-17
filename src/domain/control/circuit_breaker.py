from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Protocol

from src.domain.control.models import (
    CircuitBreakerAssessment,
    CircuitBreakerEvaluationSnapshot,
    CircuitBreakerExecutionRequest,
    CircuitBreakerGateResult,
    CircuitBreakerRecord,
    CircuitBreakerRecordDraft,
    CircuitBreakerResolutionStatus,
    CircuitBreakerRollbackLevel,
    CircuitBreakerScope,
    CircuitBreakerSeverity,
    CircuitBreakerTrigger,
)


class CircuitBreakerRepositoryPort(Protocol):
    def create_record(self, draft: CircuitBreakerRecordDraft) -> CircuitBreakerRecord:
        ...

    def list_records(
        self,
        *,
        resolution_status: CircuitBreakerResolutionStatus | None = None,
        blocked_scope: CircuitBreakerScope | None = None,
        subject_type: str | None = None,
        subject_id: str | None = None,
    ) -> list[CircuitBreakerRecord]:
        ...

    def get_latest_record(self, *, subject_type: str, subject_id: str) -> CircuitBreakerRecord | None:
        ...


class CircuitBreakerService:
    _PRIORITY = {
        "insufficient-evidence": 0,
        "major-risk-events": 1,
        "repeated-experiment-failures": 2,
        "net-profit-deterioration": 3,
        "manual-hours-over-budget": 4,
    }
    _SEVERITY_RANK = {
        CircuitBreakerSeverity.MEDIUM: 1,
        CircuitBreakerSeverity.HIGH: 2,
        CircuitBreakerSeverity.CRITICAL: 3,
    }

    def __init__(self, repository: CircuitBreakerRepositoryPort) -> None:
        self.repository = repository

    def assess(self, snapshot: CircuitBreakerEvaluationSnapshot) -> CircuitBreakerAssessment:
        normalized = self._normalize_snapshot(snapshot)
        blocked_scope = self._scope_for(normalized)
        rollback_level = self._rollback_level_for(blocked_scope)
        hit_rules: list[CircuitBreakerTrigger] = []

        if self._insufficient_evidence(normalized):
            hit_rules.append(
                CircuitBreakerTrigger(
                    rule_code="insufficient-evidence",
                    trigger_source="data-coverage",
                    trigger_reason="insufficient-evidence",
                    severity=CircuitBreakerSeverity.HIGH,
                    blocked_scope=blocked_scope,
                    rollback_level=rollback_level,
                    recovery_requirements=("collect-missing-evidence",),
                    decision_basis={"missing_sources": list(normalized.missing_sources)},
                )
            )
        if (normalized.major_risk_event_count or 0) >= 3:
            hit_rules.append(
                CircuitBreakerTrigger(
                    rule_code="major-risk-events",
                    trigger_source="risk-events",
                    trigger_reason="major-risk-events-threshold-exceeded",
                    severity=CircuitBreakerSeverity.CRITICAL,
                    blocked_scope=blocked_scope,
                    rollback_level=rollback_level,
                    recovery_requirements=("review-critical-risk-events",),
                    decision_basis={"major_risk_event_count": normalized.major_risk_event_count},
                )
            )
        if (normalized.consecutive_failed_experiments or 0) >= 3:
            hit_rules.append(
                CircuitBreakerTrigger(
                    rule_code="repeated-experiment-failures",
                    trigger_source="experiment-results",
                    trigger_reason="repeated-experiment-failures-threshold-exceeded",
                    severity=CircuitBreakerSeverity.HIGH,
                    blocked_scope=blocked_scope,
                    rollback_level=rollback_level,
                    recovery_requirements=("pause-similar-experiments",),
                    decision_basis={
                        "consecutive_failed_experiments": normalized.consecutive_failed_experiments,
                    },
                )
            )
        if self._is_net_profit_deteriorating(normalized.net_profit_series):
            hit_rules.append(
                CircuitBreakerTrigger(
                    rule_code="net-profit-deterioration",
                    trigger_source="ledger-profit-trend",
                    trigger_reason="net-profit-deterioration-detected",
                    severity=CircuitBreakerSeverity.HIGH,
                    blocked_scope=blocked_scope,
                    rollback_level=rollback_level,
                    recovery_requirements=("reassess-profit-baseline",),
                    decision_basis={"net_profit_series": list(normalized.net_profit_series)},
                )
            )
        if self._is_manual_hours_over_budget(normalized):
            hit_rules.append(
                CircuitBreakerTrigger(
                    rule_code="manual-hours-over-budget",
                    trigger_source="manual-operations",
                    trigger_reason="manual-hours-over-budget",
                    severity=CircuitBreakerSeverity.MEDIUM,
                    blocked_scope=blocked_scope,
                    rollback_level=rollback_level,
                    recovery_requirements=("reduce-manual-operations",),
                    decision_basis={
                        "manual_hours_spent": normalized.manual_hours_spent,
                        "manual_hours_budget": normalized.manual_hours_budget,
                    },
                )
            )

        ordered = tuple(sorted(hit_rules, key=self._sort_key))
        return CircuitBreakerAssessment(
            hit_rules=ordered,
            selected_trigger=ordered[0] if ordered else None,
        )

    def trigger(self, snapshot: CircuitBreakerEvaluationSnapshot) -> CircuitBreakerRecord | None:
        normalized = self._normalize_snapshot(snapshot)
        assessment = self.assess(normalized)
        selected = assessment.selected_trigger
        if selected is None:
            return None
        return self.repository.create_record(
            CircuitBreakerRecordDraft(
                subject_type=normalized.subject_type,
                subject_id=normalized.subject_id,
                trigger_source=selected.trigger_source,
                trigger_reason=selected.trigger_reason,
                severity=selected.severity,
                blocked_scope=selected.blocked_scope,
                rollback_level=selected.rollback_level,
                recovery_requirements=selected.recovery_requirements,
                hit_rule_codes=tuple(trigger.rule_code for trigger in assessment.hit_rules),
                decision_basis={
                    "selected_rule_code": selected.rule_code,
                    "selected_reason": selected.trigger_reason,
                    "hit_rule_codes": [trigger.rule_code for trigger in assessment.hit_rules],
                    "observed_at": normalized.observed_at.isoformat(),
                },
                resolution_status=CircuitBreakerResolutionStatus.ACTIVE,
                triggered_at=normalized.observed_at,
            )
        )

    def evaluate_execution(self, request: CircuitBreakerExecutionRequest) -> CircuitBreakerGateResult:
        normalized = self._normalize_request(request)
        if not normalized.is_high_risk:
            return CircuitBreakerGateResult(allowed=True, blocking_reason=None)
        active_records = self.repository.list_records(resolution_status=CircuitBreakerResolutionStatus.ACTIVE)
        blocking_record = self._find_blocking_record(active_records, normalized)
        if blocking_record is None:
            return CircuitBreakerGateResult(allowed=True, blocking_reason=None)
        if blocking_record.breaker_no in normalized.allow_active_breaker_refs:
            return CircuitBreakerGateResult(allowed=True, blocking_reason=None)
        return CircuitBreakerGateResult(
            allowed=False,
            blocking_reason="circuit-breaker-active",
            breaker_ref=blocking_record.breaker_no,
            blocked_scope=blocking_record.blocked_scope,
            severity=blocking_record.severity,
            rollback_level=blocking_record.rollback_level,
            recovery_requirements=blocking_record.recovery_requirements,
            decision_basis=blocking_record.decision_basis,
            record=blocking_record,
        )

    def _find_blocking_record(
        self,
        active_records: list[CircuitBreakerRecord],
        request: CircuitBreakerExecutionRequest,
    ) -> CircuitBreakerRecord | None:
        system_records = [record for record in active_records if record.blocked_scope == CircuitBreakerScope.SYSTEM]
        if system_records:
            return sorted(system_records, key=self._record_sort_key)[0]
        exact_records = [
            record
            for record in active_records
            if record.subject_type == request.subject_type and record.subject_id == request.subject_id
        ]
        if exact_records:
            return sorted(exact_records, key=self._record_sort_key)[0]
        return None

    def _normalize_snapshot(self, snapshot: CircuitBreakerEvaluationSnapshot) -> CircuitBreakerEvaluationSnapshot:
        return replace(
            snapshot,
            subject_type=_required_text(snapshot.subject_type, "subject_type"),
            subject_id=_required_text(snapshot.subject_id, "subject_id"),
            observed_at=snapshot.observed_at or _utc_now(),
            missing_sources=tuple(source.strip() for source in snapshot.missing_sources if source and source.strip()),
        )

    def _normalize_request(self, request: CircuitBreakerExecutionRequest) -> CircuitBreakerExecutionRequest:
        return replace(
            request,
            action_type=_required_text(request.action_type, "action_type"),
            subject_type=_required_text(request.subject_type, "subject_type"),
            subject_id=_required_text(request.subject_id, "subject_id"),
            requested_by=_required_text(request.requested_by, "requested_by"),
            requested_at=request.requested_at or _utc_now(),
            is_high_risk=bool(request.is_high_risk),
            allow_active_breaker_refs=tuple(
                _required_text(ref, "allow_active_breaker_refs")
                for ref in request.allow_active_breaker_refs
            ),
        )

    def _scope_for(self, snapshot: CircuitBreakerEvaluationSnapshot) -> CircuitBreakerScope:
        if snapshot.blocked_scope is not None:
            return snapshot.blocked_scope if isinstance(snapshot.blocked_scope, CircuitBreakerScope) else CircuitBreakerScope(snapshot.blocked_scope)
        subject_type = snapshot.subject_type.lower()
        if subject_type == "system":
            return CircuitBreakerScope.SYSTEM
        if subject_type == "strategy":
            return CircuitBreakerScope.STRATEGY
        if subject_type == "skill":
            return CircuitBreakerScope.SKILL
        return CircuitBreakerScope.RESOURCE

    def _rollback_level_for(self, scope: CircuitBreakerScope) -> CircuitBreakerRollbackLevel:
        return CircuitBreakerRollbackLevel(scope.value)

    def _insufficient_evidence(self, snapshot: CircuitBreakerEvaluationSnapshot) -> bool:
        return not snapshot.evidence_complete or bool(snapshot.missing_sources)

    def _is_net_profit_deteriorating(self, series: tuple[float, ...]) -> bool:
        return len(series) >= 3 and all(earlier > later for earlier, later in zip(series, series[1:]))

    def _is_manual_hours_over_budget(self, snapshot: CircuitBreakerEvaluationSnapshot) -> bool:
        if snapshot.manual_hours_spent is None or snapshot.manual_hours_budget is None:
            return False
        if snapshot.manual_hours_budget <= 0:
            return False
        return snapshot.manual_hours_spent > snapshot.manual_hours_budget * 1.5

    def _sort_key(self, trigger: CircuitBreakerTrigger) -> tuple[int, int]:
        return (-self._SEVERITY_RANK[trigger.severity], self._PRIORITY[trigger.rule_code])

    def _record_sort_key(self, record: CircuitBreakerRecord) -> tuple[int, datetime]:
        return (-self._SEVERITY_RANK[record.severity], record.triggered_at)


def _required_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)