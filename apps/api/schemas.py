from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str


class PageInfo(BaseModel):
    page: int
    page_size: int
    total: int
    pages: int


class AssetSummary(BaseModel):
    id: UUID
    symbol: str
    name: str
    asset_type: str
    exchange: str
    currency: str
    sector: str | None
    industry: str | None
    is_active: bool
    latest_price: Decimal | None = None
    latest_price_time: datetime | None = None
    is_demonstration_data: bool | None = None
    capability: str = "UNAVAILABLE"
    freshness: str = "UNAVAILABLE"
    feed: str = "UNAVAILABLE"
    provider: str | None = None


class AssetPage(BaseModel):
    items: list[AssetSummary]
    pagination: PageInfo


class PriceBarResponse(BaseModel):
    id: UUID
    interval: str
    event_time: datetime
    publication_time: datetime
    effective_time: datetime
    retrieval_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    adjusted_close: Decimal
    volume: int
    data_source_id: UUID
    source_name: str
    is_demonstration_data: bool


class PricePage(BaseModel):
    symbol: str
    items: list[PriceBarResponse]
    pagination: PageInfo


class WatchlistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name cannot be blank")
        return value


class WatchlistUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name cannot be blank")
        return value


class WatchlistAssetCreate(BaseModel):
    asset_id: UUID | None = None
    symbol: str | None = Field(
        default=None, min_length=1, max_length=32, pattern=r"^[A-Za-z][A-Za-z0-9.\-]*$"
    )

    @field_validator("symbol")
    @classmethod
    def uppercase_symbol(cls, value: str | None) -> str | None:
        return value.strip().upper() if value else None

    @model_validator(mode="after")
    def require_identifier(self) -> WatchlistAssetCreate:
        if self.asset_id is None and self.symbol is None:
            raise ValueError("asset_id or symbol is required")
        return self


class WatchlistAssetResponse(BaseModel):
    symbol: str
    name: str
    added_at: datetime
    latest_price: Decimal | None
    latest_price_time: datetime | None
    is_demonstration_data: bool | None
    daily_move_pct: Decimal | None = None
    freshness: str = "UNAVAILABLE"
    source: str | None = None
    feed: str = "UNAVAILABLE"
    capability: str = "UNAVAILABLE"


class WatchlistResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    assets: list[WatchlistAssetResponse]


class InvestorIdeaCreate(BaseModel):
    asset_id: UUID | None = None
    hypothesis_id: UUID | None = None
    title: str = Field(min_length=1, max_length=240)
    thesis: str = Field(min_length=1, max_length=10000)
    supporting_reasoning: str | None = Field(default=None, max_length=10000)
    risks: str | None = Field(default=None, max_length=10000)
    invalidation_condition: str | None = Field(default=None, max_length=10000)
    horizon: Literal["UNSPECIFIED", "INTRADAY_DAY", "SWING", "LONG_TERM"] = "UNSPECIFIED"
    lifecycle: Literal["DRAFT", "RESEARCHING", "READY_TO_TEST", "DECIDED", "CLOSED"] = "DRAFT"
    decision: Literal["UNDECIDED", "TRADE", "NO_TRADE"] = "UNDECIDED"


class LinkedInvestmentCase(BaseModel):
    cutoff: AwareDatetime
    observation_id: UUID
    evidence_id: UUID
    backtest_id: UUID
    portfolio_id: UUID
    conclusion: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class InvestorIdeaUpdate(BaseModel):
    linked_case: LinkedInvestmentCase | None = None
    title: str | None = Field(default=None, min_length=1, max_length=240)
    thesis: str | None = Field(default=None, min_length=1, max_length=10000)
    supporting_reasoning: str | None = Field(default=None, max_length=10000)
    risks: str | None = Field(default=None, max_length=10000)
    invalidation_condition: str | None = Field(default=None, max_length=10000)
    horizon: Literal["UNSPECIFIED", "INTRADAY_DAY", "SWING", "LONG_TERM"] | None = None
    lifecycle: Literal["DRAFT", "RESEARCHING", "READY_TO_TEST", "DECIDED", "CLOSED"] | None = None
    decision: Literal["UNDECIDED", "TRADE", "NO_TRADE"] | None = None


class InvestorIdeaEvidenceCreate(BaseModel):
    evidence_id: UUID
    relationship: Literal["SUPPORTING", "CONTRADICTING", "CONSIDERED"] = "CONSIDERED"


class InvestorIdeaDecisionRecordResponse(BaseModel):
    id: UUID
    decision: str
    decision_context: dict[str, Any]
    recorded_at: datetime


class InvestorIdeaEvidenceResponse(BaseModel):
    id: UUID
    evidence_id: UUID
    relationship: str
    created_at: datetime


class InvestorIdeaPaperOutcomeResponse(BaseModel):
    order_id: UUID
    portfolio_id: UUID
    portfolio_name: str
    decision_id: UUID
    execution_decision: str
    execution_recorded_at: datetime
    decision_context: dict[str, Any]
    symbol: str
    side: str
    requested_quantity: Decimal
    order_status: str
    submitted_at: datetime
    cancelled_at: datetime | None
    rejection_reason: str | None
    filled_quantity: Decimal
    average_fill_price: Decimal | None
    last_filled_at: datetime | None
    current_position_status: str
    current_position_quantity: Decimal | None
    current_position_average_cost: Decimal | None
    current_position_mark_price: Decimal | None
    current_position_realized_pnl: Decimal | None
    current_position_unrealized_pnl: Decimal | None
    attributable_realized_pnl: Decimal | None = None
    attributable_unrealized_pnl: Decimal | None = None
    attributable_total_pnl: Decimal | None = None
    attribution_status: str


class InvestorIdeaHistoryResponse(BaseModel):
    decisions: list[InvestorIdeaDecisionRecordResponse]
    evidence: list[InvestorIdeaEvidenceResponse]
    backtest_ids: list[UUID]
    paper_order_ids: list[UUID]
    paper_outcomes: list[InvestorIdeaPaperOutcomeResponse]


class InvestorIdeaResponse(BaseModel):
    id: UUID
    asset_id: UUID | None
    asset_symbol: str | None
    asset_name: str | None
    hypothesis_id: UUID | None
    title: str
    thesis: str
    supporting_reasoning: str | None
    risks: str | None
    invalidation_condition: str | None
    horizon: str
    lifecycle: str
    decision: str
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DataSourceResponse(BaseModel):
    id: UUID
    name: str
    provider_type: str
    is_enabled: bool
    health: str
    last_successful_retrieval: datetime | None
    stored_records: int
    freshness_status: str
    license_notes: str


class SystemInfoResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app_name: str
    version: str
    environment: str
    database_engine: str
    demonstration_mode: bool
    authentication_mode: str
    database_health: str
    tracked_assets: int
    watchlists: int
    demonstration_bars: int
    warning: str
