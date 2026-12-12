from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.dependencies import get_db, get_workspace_context
from apps.api.import_visibility import manifest_query
from apps.api.schemas import (
    InvestorIdeaCreate,
    InvestorIdeaDecisionRecordResponse,
    InvestorIdeaEvidenceCreate,
    InvestorIdeaEvidenceResponse,
    InvestorIdeaHistoryResponse,
    InvestorIdeaPaperOutcomeResponse,
    InvestorIdeaResponse,
    InvestorIdeaUpdate,
    LinkedInvestmentCase,
)
from packages.core.time import utc_now
from packages.database.models import (
    Asset,
    BacktestRun,
    DataManifest,
    EvidenceRecord,
    ImportJob,
    InvestorIdea,
    InvestorIdeaDecisionRecord,
    InvestorIdeaEvidence,
    MacroObservation,
    MacroSeries,
    PaperFill,
    PaperOrder,
    PaperPortfolio,
    PaperPosition,
    ResearchHypothesis,
)
from packages.paper_trading.risk import portfolio_marks
from packages.provenance import record_audit_event
from packages.security import WorkspaceContext

router = APIRouter(prefix="/ideas", tags=["ideas"])


def _serialize(item: InvestorIdea, asset: Asset | None) -> InvestorIdeaResponse:
    return InvestorIdeaResponse(
        id=item.id,
        asset_id=item.asset_id,
        asset_symbol=asset.symbol if asset else None,
        asset_name=asset.name if asset else None,
        hypothesis_id=item.hypothesis_id,
        title=item.title,
        thesis=item.thesis,
        supporting_reasoning=item.supporting_reasoning,
        risks=item.risks,
        invalidation_condition=item.invalidation_condition,
        horizon=item.horizon,
        lifecycle=item.lifecycle,
        decision=item.decision,
        decided_at=item.decided_at,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _idea(session: Session, context: WorkspaceContext, idea_id: UUID) -> InvestorIdea:
    item = session.scalar(
        select(InvestorIdea).where(
            InvestorIdea.id == idea_id, InvestorIdea.workspace_id == context.workspace_id
        )
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Idea was not found")
    return item


def _asset(session: Session, asset_id: UUID | None) -> Asset | None:
    if asset_id is None:
        return None
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=422, detail="Canonical asset was not found")
    return asset


def _hypothesis(session: Session, context: WorkspaceContext, hypothesis_id: UUID | None) -> None:
    if (
        hypothesis_id is not None
        and session.scalar(
            select(ResearchHypothesis.id).where(
                ResearchHypothesis.id == hypothesis_id,
                ResearchHypothesis.workspace_id == context.workspace_id,
            )
        )
        is None
    ):
        raise HTTPException(status_code=422, detail="Workspace hypothesis was not found")


def _decision_context(item: InvestorIdea, asset: Asset | None) -> dict[str, str | None]:
    return {
        "asset_id": str(item.asset_id) if item.asset_id else None,
        "asset_symbol": asset.symbol if asset else None,
        "title": item.title,
        "thesis": item.thesis,
        "horizon": item.horizon,
        "invalidation_condition": item.invalidation_condition,
    }


def _record_decision(
    session: Session,
    item: InvestorIdea,
    asset: Asset | None,
    linked_case: dict[str, Any] | None = None,
) -> None:
    snapshot: dict[str, Any] = _decision_context(item, asset)
    if linked_case is not None:
        snapshot["linked_case"] = linked_case
    session.add(
        InvestorIdeaDecisionRecord(
            workspace_id=item.workspace_id,
            idea_id=item.id,
            actor_user_id=session.info.get("actor_user_id"),
            decision=item.decision,
            decision_context=snapshot,
        )
    )


def _linked_case(
    session: Session, item: InvestorIdea, asset: Asset | None, case: LinkedInvestmentCase
) -> dict[str, Any]:
    if item.decision != "NO_TRADE" or asset is None:
        raise HTTPException(
            422, "A linked case requires a security and an explicit NO_TRADE decision"
        )
    if not (item.supporting_reasoning or "").strip() or not (item.risks or "").strip():
        raise HTTPException(422, "Record analysis assumptions and downside before saving the case")
    if case.cutoff > utc_now():
        raise HTTPException(422, "The research cutoff cannot be in the future")
    observation = session.get(MacroObservation, case.observation_id)
    if (
        observation is None
        or observation.numeric_value is None
        or "stale" in observation.quality_flags
        or observation.revision_time > case.cutoff
        or observation.observation_time > case.cutoff
        or observation.simulation_eligible_time > case.cutoff
    ):
        raise HTTPException(422, "Macro observation is unavailable at the cutoff")
    manifest = session.scalar(
        manifest_query().where(
            DataManifest.id == observation.manifest_id, ImportJob.workspace_id == item.workspace_id
        )
    )
    series = session.get(MacroSeries, observation.series_id)
    if manifest is None or series is None:
        raise HTTPException(422, "Macro provenance is unavailable")
    evidence = session.scalar(
        select(EvidenceRecord)
        .join(InvestorIdeaEvidence, InvestorIdeaEvidence.evidence_id == EvidenceRecord.id)
        .where(
            InvestorIdeaEvidence.idea_id == item.id,
            InvestorIdeaEvidence.workspace_id == item.workspace_id,
            EvidenceRecord.workspace_id == item.workspace_id,
            EvidenceRecord.id == case.evidence_id,
            EvidenceRecord.publication_time <= case.cutoff,
            EvidenceRecord.simulation_eligible_time <= case.cutoff,
        )
    )
    if evidence is None:
        raise HTTPException(422, "Linked evidence is unavailable at the cutoff")
    run = session.scalar(
        select(BacktestRun).where(
            BacktestRun.id == case.backtest_id,
            BacktestRun.workspace_id == item.workspace_id,
            BacktestRun.originating_idea_id == item.id,
            BacktestRun.status == "completed",
            BacktestRun.end_time <= case.cutoff,
        )
    )
    if run is None or asset.symbol not in run.asset_symbols or not run.is_hypothetical:
        raise HTTPException(422, "A completed hypothetical test of this idea is required")
    portfolio = session.scalar(
        select(PaperPortfolio).where(
            PaperPortfolio.id == case.portfolio_id, PaperPortfolio.workspace_id == item.workspace_id
        )
    )
    if portfolio is None:
        raise HTTPException(422, "Paper portfolio is unavailable in this workspace")
    return {
        **case.model_dump(mode="json"),
        "macro_series": series.external_id,
        "macro_manifest_id": str(manifest.id),
        "macro_manifest_checksum": manifest.checksum,
        "macro_source": manifest.source_id,
        "macro_quality_flags": observation.quality_flags,
        "macro_value": observation.source_value,
        "macro_observed_at": observation.observation_time.isoformat(),
        "macro_revised_at": observation.revision_time.isoformat(),
        "macro_eligible_at": observation.simulation_eligible_time.isoformat(),
        "evidence_source": evidence.source_record_identifier,
        "evidence_checksum": evidence.checksum,
        "evidence_eligible_at": evidence.simulation_eligible_time.isoformat(),
        "analysis_assumptions": item.supporting_reasoning,
        "analysis_downside": item.risks,
        "analysis_classification": run.data_classification,
        "portfolio_name": portfolio.name,
        "portfolio_implication": "No simulated allocation change",
    }


def _validate_state(lifecycle: str, decision: str) -> None:
    if lifecycle == "DECIDED" and decision == "UNDECIDED":
        raise HTTPException(status_code=422, detail="A decided idea requires TRADE or NO_TRADE")
    if decision != "UNDECIDED" and lifecycle != "DECIDED":
        raise HTTPException(
            status_code=422, detail="TRADE and NO_TRADE require the DECIDED lifecycle"
        )


@router.get("", response_model=list[InvestorIdeaResponse])
def list_ideas(
    context: WorkspaceContext = Depends(get_workspace_context), session: Session = Depends(get_db)
) -> list[InvestorIdeaResponse]:
    items = session.scalars(
        select(InvestorIdea)
        .where(InvestorIdea.workspace_id == context.workspace_id)
        .order_by(InvestorIdea.updated_at.desc())
    ).all()
    assets = {
        asset.id: asset
        for asset in session.scalars(
            select(Asset).where(Asset.id.in_([item.asset_id for item in items if item.asset_id]))
        )
    }
    return [
        _serialize(item, assets.get(item.asset_id) if item.asset_id else None) for item in items
    ]


@router.post("", response_model=InvestorIdeaResponse, status_code=status.HTTP_201_CREATED)
def create_idea(
    payload: InvestorIdeaCreate,
    context: WorkspaceContext = Depends(get_workspace_context),
    session: Session = Depends(get_db),
) -> InvestorIdeaResponse:
    _validate_state(payload.lifecycle, payload.decision)
    asset = _asset(session, payload.asset_id)
    _hypothesis(session, context, payload.hypothesis_id)
    item = InvestorIdea(workspace_id=context.workspace_id, **payload.model_dump())
    if item.decision != "UNDECIDED":
        item.decided_at = utc_now()
    session.add(item)
    session.flush()
    if item.decision != "UNDECIDED":
        _record_decision(session, item, asset)
    record_audit_event(
        session,
        action="idea.created",
        entity_type="idea",
        entity_id=item.id,
        details={"asset_id": str(item.asset_id) if item.asset_id else None},
    )
    session.commit()
    return _serialize(item, asset)


@router.get("/{idea_id}", response_model=InvestorIdeaResponse)
def get_idea(
    idea_id: UUID,
    context: WorkspaceContext = Depends(get_workspace_context),
    session: Session = Depends(get_db),
) -> InvestorIdeaResponse:
    item = _idea(session, context, idea_id)
    return _serialize(item, _asset(session, item.asset_id))


@router.patch("/{idea_id}", response_model=InvestorIdeaResponse)
def update_idea(
    idea_id: UUID,
    payload: InvestorIdeaUpdate,
    context: WorkspaceContext = Depends(get_workspace_context),
    session: Session = Depends(get_db),
) -> InvestorIdeaResponse:
    item = _idea(session, context, idea_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"linked_case"})
    for field in ("title", "thesis", "horizon", "lifecycle", "decision"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
    previous_decision = item.decision
    lifecycle = changes.get("lifecycle", item.lifecycle)
    decision = changes.get("decision", item.decision)
    _validate_state(lifecycle, decision)
    for field, value in changes.items():
        setattr(item, field, value)
    if "decision" in changes:
        item.decided_at = utc_now() if decision != "UNDECIDED" else None
    item.updated_at = utc_now()
    asset = _asset(session, item.asset_id)
    snapshot = (
        _linked_case(session, item, asset, payload.linked_case) if payload.linked_case else None
    )
    if snapshot is not None or ("decision" in changes and decision != previous_decision):
        _record_decision(session, item, asset, snapshot)
    record_audit_event(
        session,
        action="idea.updated",
        entity_type="idea",
        entity_id=item.id,
        details={"fields": sorted(changes), "linked_case_saved": snapshot is not None},
    )
    session.commit()
    return _serialize(item, _asset(session, item.asset_id))


@router.post(
    "/{idea_id}/evidence",
    response_model=InvestorIdeaEvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def link_evidence(
    idea_id: UUID,
    payload: InvestorIdeaEvidenceCreate,
    context: WorkspaceContext = Depends(get_workspace_context),
    session: Session = Depends(get_db),
) -> InvestorIdeaEvidenceResponse:
    item = _idea(session, context, idea_id)
    evidence = session.scalar(
        select(EvidenceRecord).where(EvidenceRecord.id == payload.evidence_id)
    )
    if evidence is None or evidence.workspace_id != context.workspace_id:
        raise HTTPException(status_code=404, detail="Evidence was not found")
    link = InvestorIdeaEvidence(
        workspace_id=context.workspace_id,
        idea_id=item.id,
        evidence_id=evidence.id,
        relationship=payload.relationship,
    )
    try:
        session.add(link)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Evidence link already exists") from exc
    return InvestorIdeaEvidenceResponse(
        id=link.id,
        evidence_id=link.evidence_id,
        relationship=link.relationship,
        created_at=link.created_at,
    )


@router.get("/{idea_id}/history", response_model=InvestorIdeaHistoryResponse)
def idea_history(
    idea_id: UUID,
    context: WorkspaceContext = Depends(get_workspace_context),
    session: Session = Depends(get_db),
) -> InvestorIdeaHistoryResponse:
    item = _idea(session, context, idea_id)
    decisions = session.scalars(
        select(InvestorIdeaDecisionRecord)
        .where(InvestorIdeaDecisionRecord.idea_id == item.id)
        .order_by(
            InvestorIdeaDecisionRecord.recorded_at.desc(), InvestorIdeaDecisionRecord.id.desc()
        )
    ).all()
    evidence = session.scalars(
        select(InvestorIdeaEvidence)
        .where(InvestorIdeaEvidence.idea_id == item.id)
        .order_by(InvestorIdeaEvidence.created_at.desc())
    ).all()
    decision_ids = [record.id for record in decisions]
    orders_and_portfolios = (
        session.execute(
            select(PaperOrder, PaperPortfolio)
            .join(PaperPortfolio, PaperOrder.portfolio_id == PaperPortfolio.id)
            .where(
                PaperOrder.originating_decision_id.in_(decision_ids),
                PaperPortfolio.workspace_id == context.workspace_id,
            )
            .order_by(PaperOrder.submitted_at.desc())
        ).all()
        if decision_ids
        else []
    )
    orders = [order for order, _ in orders_and_portfolios]
    fills_by_order: dict[UUID, list[PaperFill]] = defaultdict(list)
    if orders:
        for fill in session.scalars(
            select(PaperFill).where(PaperFill.order_id.in_([order.id for order in orders]))
        ):
            fills_by_order[fill.order_id].append(fill)
    positions = (
        {
            (position.portfolio_id, position.asset_id): position
            for position in session.scalars(
                select(PaperPosition).where(
                    PaperPosition.portfolio_id.in_([order.portfolio_id for order in orders])
                )
            )
        }
        if orders
        else {}
    )
    portfolios = {portfolio.id: portfolio for _, portfolio in orders_and_portfolios}
    marks = {
        portfolio.id: portfolio_marks(session, portfolio)[2] for portfolio in portfolios.values()
    }
    decisions_by_id = {record.id: record for record in decisions}
    outcomes = []
    for order, portfolio in orders_and_portfolios:
        fills = fills_by_order[order.id]
        filled_quantity = sum((fill.quantity for fill in fills), Decimal("0"))
        average_fill_price = (
            sum((fill.quantity * fill.price for fill in fills), Decimal("0")) / filled_quantity
            if filled_quantity
            else None
        )
        position = positions.get((order.portfolio_id, order.asset_id))
        mark = marks[portfolio.id].get(order.asset.symbol)
        current_position_status = (
            "UNAVAILABLE" if position is None else "OPEN" if position.quantity else "CLOSED"
        )
        current_position_unrealized_pnl = (
            (mark[1].close - position.average_cost) * position.quantity
            if mark and position
            else None
        )
        if order.originating_decision_id is None:
            continue
        decision = decisions_by_id[order.originating_decision_id]
        outcomes.append(
            InvestorIdeaPaperOutcomeResponse(
                order_id=order.id,
                portfolio_id=portfolio.id,
                portfolio_name=portfolio.name,
                decision_id=decision.id,
                execution_decision=decision.decision,
                execution_recorded_at=decision.recorded_at,
                decision_context=decision.decision_context,
                symbol=order.asset.symbol,
                side=order.side,
                requested_quantity=order.quantity,
                order_status=order.status,
                submitted_at=order.submitted_at,
                cancelled_at=order.cancelled_at,
                rejection_reason=order.rejection_reason,
                filled_quantity=filled_quantity,
                average_fill_price=average_fill_price,
                last_filled_at=max((fill.filled_at for fill in fills), default=None),
                current_position_status=current_position_status,
                current_position_quantity=position.quantity if position else None,
                current_position_average_cost=position.average_cost if position else None,
                current_position_mark_price=mark[1].close if mark else None,
                current_position_realized_pnl=position.realized_pnl if position else None,
                current_position_unrealized_pnl=current_position_unrealized_pnl,
                attribution_status="UNAVAILABLE_SHARED_PORTFOLIO_POSITION",
            )
        )
    return InvestorIdeaHistoryResponse(
        decisions=[
            InvestorIdeaDecisionRecordResponse(
                id=record.id,
                decision=record.decision,
                decision_context=record.decision_context,
                recorded_at=record.recorded_at,
            )
            for record in decisions
        ],
        evidence=[
            InvestorIdeaEvidenceResponse(
                id=link.id,
                evidence_id=link.evidence_id,
                relationship=link.relationship,
                created_at=link.created_at,
            )
            for link in evidence
        ],
        backtest_ids=list(
            session.scalars(
                select(BacktestRun.id).where(BacktestRun.originating_idea_id == item.id)
            )
        ),
        paper_order_ids=[order.id for order in orders],
        paper_outcomes=outcomes,
    )
