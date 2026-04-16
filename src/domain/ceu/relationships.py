from __future__ import annotations

from typing import Protocol

from src.domain.ceu.ledger_summary import LedgerEntrySource
from src.domain.ceu.models import (
    CEUAssociatedStrategyView,
    CEUAssociationCompleteness,
    CEURelationshipDetail,
    CEURelationshipGovernanceItem,
    CEUStrategyAssociation,
    StrategyAssociatedCEUView,
    StrategyRelationshipDetail,
)
from src.domain.ceu.service import CEUService, _association_value
from src.domain.strategy.models import StrategyCardRecord, StrategyCardStatus


class CEUReader(Protocol):
    def get_by_ceu_no(self, ceu_no: str):
        ...


class StrategyReader(Protocol):
    def get_by_card_no(self, card_no: str) -> StrategyCardRecord:
        ...


class AssociationRepository(Protocol):
    def associate(
        self,
        ceu_no: str,
        strategy_card_no: str,
        *,
        associated_by: str,
        association_reason: str,
    ) -> CEUStrategyAssociation:
        ...

    def remove(self, ceu_no: str, strategy_card_no: str) -> None:
        ...

    def list_by_ceu(self, ceu_no: str) -> list[CEUStrategyAssociation]:
        ...

    def list_by_strategy_card(self, strategy_card_no: str) -> list[CEUStrategyAssociation]:
        ...


class CEUSummaryProvider(Protocol):
    def load(self, ceu_no: str):
        ...


class CEUStrategyRelationshipService:
    def __init__(
        self,
        *,
        ceu_repository: CEUReader,
        strategy_repository: StrategyReader,
        association_repository: AssociationRepository,
        ceu_service: CEUService,
        ceu_summary_provider: CEUSummaryProvider,
    ) -> None:
        self.ceu_repository = ceu_repository
        self.strategy_repository = strategy_repository
        self.association_repository = association_repository
        self.ceu_service = ceu_service
        self.ceu_summary_provider = ceu_summary_provider

    def associate(
        self,
        ceu_no: str,
        strategy_card_no: str,
        *,
        associated_by: str,
        association_reason: str,
    ) -> CEUStrategyAssociation:
        self.ceu_repository.get_by_ceu_no(ceu_no)
        self.strategy_repository.get_by_card_no(strategy_card_no)
        association = self.association_repository.associate(
            ceu_no,
            strategy_card_no,
            associated_by=associated_by,
            association_reason=association_reason,
        )
        return association

    def remove(self, ceu_no: str, strategy_card_no: str) -> None:
        self.association_repository.remove(ceu_no, strategy_card_no)
        self.ceu_service.run_governance_check()

    def get_ceu_relationship_detail(self, ceu_no: str) -> CEURelationshipDetail:
        detail = self.ceu_service.get_detail(ceu_no)
        associated: list[CEUAssociatedStrategyView] = []
        for association in self.association_repository.list_by_ceu(ceu_no):
            card_no = _association_value(association, "strategy_card_no")
            try:
                card = self.strategy_repository.get_by_card_no(card_no)
                status = card.status
                latest_result_evidence = card.latest_result_evidence
                last_transition_reason = card.last_transition_reason
            except LookupError:
                status = None
                latest_result_evidence = None
                last_transition_reason = None
            associated.append(
                CEUAssociatedStrategyView(
                    card_no=card_no,
                    status=status,
                    latest_result_evidence=latest_result_evidence,
                    last_transition_reason=last_transition_reason,
                    associated_at=_association_value(association, "associated_at"),
                    association_reason=_association_value(association, "association_reason"),
                    link_ref=card_no,
                )
            )
        return CEURelationshipDetail(
            ceu=detail.ceu,
            performance_summary=detail.performance_summary,
            risk_summary=detail.risk_summary,
            labor_summary=detail.labor_summary,
            associated_strategies=tuple(associated),
            association_completeness=detail.association_completeness,
        )

    def get_strategy_relationship_detail(self, strategy_card_no: str) -> StrategyRelationshipDetail:
        card = self.strategy_repository.get_by_card_no(strategy_card_no)
        associated_ceus: list[StrategyAssociatedCEUView] = []
        for association in self.association_repository.list_by_strategy_card(strategy_card_no):
            ceu_no = _association_value(association, "ceu_no")
            detail = self.ceu_service.get_detail(ceu_no)
            associated_ceus.append(
                StrategyAssociatedCEUView(
                    ceu_no=detail.ceu.ceu_no,
                    status=detail.ceu.status,
                    performance_summary=detail.performance_summary,
                    risk_summary=detail.risk_summary,
                    governance_snapshot=detail.ceu.governance,
                    associated_at=_association_value(association, "associated_at"),
                    association_reason=_association_value(association, "association_reason"),
                )
            )
        return StrategyRelationshipDetail(
            card_no=card.card_no,
            status=card.status,
            latest_result_evidence=card.latest_result_evidence,
            last_transition_reason=card.last_transition_reason,
            associated_ceus=tuple(associated_ceus),
        )

    def list_relationship_governance_queue(self) -> list[CEURelationshipGovernanceItem]:
        items: list[CEURelationshipGovernanceItem] = []
        for ceu in self.ceu_service.list_governance_queue():
            completeness = self.ceu_service.get_detail(ceu.ceu_no).association_completeness
            items.append(
                CEURelationshipGovernanceItem(
                    ceu=ceu,
                    governance=ceu.governance,
                    association_completeness=completeness,
                )
            )
        return items